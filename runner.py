# =====================================================================
#  常駐ランナー（GitHub Actions）：中央①〜④・WIN5・南関東トリプル馬単を、決まった時刻に動かす
#   GitHubの「時刻指定の起動」は数時間遅れることがあるため、このランナーが動き続けて時刻を見て仕事をする。
#   1回の実行は最長約5時間半。決まった区切りの時刻になったら、次のランナーを起動してから終わる。
#   途中で止まった仕事は、次のランナーが続きから動かす（どの仕事が済んだかは data/state/runner_日付.json）。
# =====================================================================
import os, sys, json, time, signal, subprocess
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

JST = ZoneInfo('Asia/Tokyo')
STATE = 'data/state'
os.makedirs(STATE, exist_ok=True)
HANDOFF = ['01:00', '06:00', '11:30', '16:50', '21:30']     # ランナーを交代する時刻（予想の時間を避けている）
SAVE_EVERY = 300                                            # 何秒ごとにGitHubへ保存するか
PY = sys.executable

#  名前, 開始, 終了（この時刻を過ぎたら、その日はもう始めない）, コマンド, 先に済んでいる必要がある仕事
TASKS = [
    ('中央_準備',        '07:00', '12:00', ['keiba_auto.py', 'prepare'], None),
    ('中央_予想',        '08:30', '16:45', ['keiba_auto.py', 'live', '-16:45'], '中央_準備'),
    ('中央_答え合わせ1', '17:30', '21:59', ['keiba_auto.py', 'settle'], None),
    ('中央_答え合わせ2', '22:00', '23:50', ['keiba_auto.py', 'settle'], None),
    ('WIN5_予想',        '11:00', '16:30', ['win5_auto.py', 'predict'], None),
    ('WIN5_答え合わせ1', '18:00', '21:59', ['win5_auto.py', 'settle'], None),
    ('WIN5_答え合わせ2', '22:05', '23:50', ['win5_auto.py', 'settle'], None),
    ('トリプル_記録',    '09:00', '21:00', ['triple_auto.py', 'predict'], None),
    ('トリプル_答え合わせ1', '22:30', '23:50', ['triple_auto.py', 'settle'], None),
    ('トリプル_答え合わせ2', '07:30', '10:00', ['triple_auto.py', 'settle'], None),
]
MAX_TRY = 3
RETRY_MIN = 10


def now():
    return datetime.now(JST)


def at(day, hm):
    h, m = map(int, hm.split(':'))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=JST)


def log(*a):
    print(f'[{now():%m-%d %H:%M}]', *a, flush=True)


def git(*a):
    return subprocess.run(['git', *a], capture_output=True, text=True)


def save(msg):
    git('add', '-A', 'data', 'models', 'report_jra.md', 'report_win5.md', 'report_triple.md')
    if git('diff', '--cached', '--quiet').returncode == 0:
        return
    git('commit', '-q', '-m', msg)
    for _ in range(3):
        if git('pull', '--rebase', '--autostash', '-q').returncode == 0 and git('push', '-q').returncode == 0:
            log('GitHubに保存しました'); return
        git('rebase', '--abort')
        time.sleep(5)
    log('保存に失敗しました（次の回にまとめて保存します）')


def state_path(day):
    return f'{STATE}/runner_{day:%Y%m%d}.json'


def load_state(day):
    p = state_path(day)
    return json.load(open(p)) if os.path.exists(p) else {}


def put_state(day, st):
    json.dump(st, open(state_path(day), 'w'), ensure_ascii=False, indent=1)


def next_handoff(start):
    """start から15分以上あとの、いちばん近い交代時刻"""
    cands = []
    for d in (0, 1):
        day = (start + timedelta(days=d)).date()
        cands += [at(day, h) for h in HANDOFF]
    return min(c for c in cands if c >= start + timedelta(minutes=15))


def dispatch_next():
    r = subprocess.run(['gh', 'workflow', 'run', 'runner.yml', '--ref', 'main'], capture_output=True, text=True)
    log('次のランナーを起動しました' if r.returncode == 0 else f'次のランナーの起動に失敗：{r.stderr[:200]}')


def main():
    start = now()
    stop = next_handoff(start)
    force = set()
    if len(sys.argv) > 1 and sys.argv[1] == 'test':          # テスト：python runner.py test 分 [仕事名,仕事名]
        stop = start + timedelta(minutes=int(sys.argv[2]) if len(sys.argv) > 2 else 5)
        force = set(sys.argv[3].split(',')) if len(sys.argv) > 3 else set()
    log(f'ランナー開始。{stop:%m-%d %H:%M} に次のランナーと交代します')
    env = dict(os.environ, KEIBA_RUNNER='1', PYTHONUNBUFFERED='1')
    running = {}                     # 名前 -> (Popen, 日付)
    last_save = time.time()
    while True:
        t = now()
        if t >= stop:
            break
        day = t.date()
        st = load_state(day)
        # 終わった仕事を確認
        for name, (p, d) in list(running.items()):
            rc = p.poll()
            if rc is None:
                continue
            s = load_state(d)
            e = s.get(name, {})
            e['tries'] = e.get('tries', 0) + 1
            e['last_rc'], e['last_end'] = rc, f'{now():%H:%M}'
            if rc == 0:
                e['done'] = True
                log(f'{name}：終わりました')
            else:
                log(f'{name}：エラーで終わりました（{rc}）。{RETRY_MIN}分後にやり直します（{e["tries"]}/{MAX_TRY}回目）')
            s[name] = e
            put_state(d, s)
            del running[name]
            save(f'{name} {now():%Y-%m-%d %H:%M}')
            last_save = time.time()
        st = load_state(day)
        # 始める仕事を探す
        for name, a, b, cmd, need in TASKS:
            if name in running:
                continue
            e = st.get(name, {})
            if e.get('done') or e.get('tries', 0) >= MAX_TRY:
                continue
            if not (at(day, a) <= t < at(day, b)) and name not in force:
                continue
            if need and not st.get(need, {}).get('done'):
                continue
            if e.get('last_end'):
                le = at(day, e['last_end'])
                if t < le + timedelta(minutes=RETRY_MIN):
                    continue
            log(f'{name}：始めます（{" ".join(cmd)}）')
            running[name] = (subprocess.Popen([PY, *cmd], env=env), day)
        if time.time() - last_save > SAVE_EVERY:
            save(f'記録 {now():%Y-%m-%d %H:%M}')
            last_save = time.time()
        time.sleep(20)
    # 交代
    log('交代の時刻です。動いている仕事を止めて、次のランナーに引き継ぎます')
    if not (len(sys.argv) > 1 and sys.argv[1] == 'test'):
        dispatch_next()
    for name, (p, d) in running.items():
        p.send_signal(signal.SIGTERM)
    for name, (p, d) in running.items():
        try:
            p.wait(timeout=30)
        except subprocess.TimeoutExpired:
            p.kill()
        log(f'{name}：途中で止めました（次のランナーが続きから動かします）')
    save(f'ランナー交代 {now():%Y-%m-%d %H:%M}')


if __name__ == '__main__':
    main()
