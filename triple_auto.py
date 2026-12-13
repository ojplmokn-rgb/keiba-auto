# =====================================================================
#  南関東 トリプル馬単（SPAT4 LOTO）自動記録・答え合わせ（GitHub Actions用）  お金はかけない記録
#   python triple_auto.py predict … 今日の南関東の最終3レースを調べ、1つ目のレースの発走20分前まで待って
#                                   その時点の単勝オッズ（途中経過）を記録する
#   python triple_auto.py settle  … 地方競馬情報サイトの公式の払戻（トリプル馬単）で答え合わせし、
#                                   report_triple.md を更新する
#  記録する買い方は、記録した時点の人気順で決める（自作の指数は、のちほど追加予定）
#  マナー：netkeibaにはログインしない／待ち時間は短くしない
# =====================================================================
import os, re, sys, json, time, subprocess
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import requests
from bs4 import BeautifulSoup

MODE = sys.argv[1] if len(sys.argv) > 1 else 'predict'
JST = ZoneInfo('Asia/Tokyo')
NOW = datetime.now(JST)
TODAY = NOW.strftime('%Y%m%d')
OUT = 'data/triple'
REPORT = 'report_triple.md'
LOG = f'{OUT}/triple_成績.csv'
os.makedirs(OUT, exist_ok=True)
JO = {'42': '浦和', '43': '船橋', '44': '大井', '45': '川崎'}
BABA = {'42': 18, '43': 19, '44': 20, '45': 21}          # 地方競馬情報サイトの競馬場コード
LEAD_MIN = 20                                            # 1つ目のレースの発走の何分前に記録するか
WAIT = 3.0
OWNER = 'ojplmokn-rgb'
print(f'トリプル馬単 自動記録　モード：{MODE}　{NOW:%Y-%m-%d %H:%M}')

S = requests.Session()
S.headers.update({'User-Agent': 'Mozilla/5.0 (personal research, low rate)'})


def get(url, wait=WAIT):
    for _ in range(3):
        try:
            r = S.get(url, timeout=30)
            time.sleep(wait)
            if r.status_code == 200:
                try:
                    return r.content.decode('utf-8')
                except UnicodeDecodeError:
                    return r.content.decode('euc_jp', errors='replace')
        except Exception:
            time.sleep(5)
    return None


def to_int(x):
    m = re.search(r'\d+', str(x).replace(',', ''))
    return int(m.group()) if m else None


# ---------- 買い方（記録した時点の人気で決める） ----------
#  名前: (1着に置く人気, 2着に置く人気)  ※各レース同じ形。点数は3レースの掛け算
STRATS = {
    'B 1・2番人気の裏表': ([1, 2], [1, 2]),
    'C 1番人気→2〜4番人気': ([1], [2, 3, 4]),
    'D 1〜3番人気ボックス': ([1, 2, 3], [1, 2, 3]),
    'E 1・2番人気→1〜4番人気': ([1, 2], [1, 2, 3, 4]),
    'F 1〜3番人気→4〜7番人気（人気薄が2着）': ([1, 2, 3], [4, 5, 6, 7]),
}


def leg_points(a, b, field):
    return sum(1 for x in a for y in b if x != y and x <= field and y <= field)


# ---------- 通知（その日のIssueにコメント） ----------
def gh(*a):
    return subprocess.run(['gh', *a], capture_output=True, text=True)


def notify(day, text):
    if not os.environ.get('GITHUB_ACTIONS'):
        print('（通知）\n' + text[:3000]); return
    fp = f'{OUT}/issue_{day}.txt'
    num = open(fp).read().strip() if os.path.exists(fp) else None
    if not num:
        r = gh('issue', 'create', '--title', f'{day[:4]}-{day[4:6]}-{day[6:]} トリプル馬単の記録', '--assignee', OWNER,
               '--body', f'@{OWNER} 南関東トリプル馬単の記録です（お金はかけない記録）。答え合わせもここに届きます。')
        m = re.search(r'/issues/(\d+)', r.stdout)
        if not m:
            print('通知を作れませんでした：', r.stderr[:200]); return
        num = m.group(1)
        open(fp, 'w').write(num)
    r = gh('issue', 'comment', num, '--body', f'@{OWNER} ' + text)
    if r.returncode != 0:
        print('通知できませんでした：', r.stderr[:200])


# ---------- netkeiba（地方） ----------
def nankan_targets(day):
    """{競馬場コード: [最終3レースのrace_id]}"""
    h = get(f'https://nar.netkeiba.com/top/race_list_sub.html?kaisai_date={day}')
    if not h:
        return None
    ids = sorted(set(i for i in re.findall(r'race_id=(\d{12})', h)
                     if i[4:6] in JO and i[6:10] == day[4:]))
    out = {}
    for jo in sorted(set(i[4:6] for i in ids)):
        r = sorted(i for i in ids if i[4:6] == jo)
        if len(r) >= 3:
            out[jo] = r[-3:]
    return out


def post_time(rid, day):
    h = get(f'https://nar.netkeiba.com/race/shutuba.html?race_id={rid}')
    if not h:
        return None, ''
    soup = BeautifulSoup(h, 'html.parser')
    d1 = soup.select_one('.RaceData01')
    d1 = d1.get_text(' ', strip=True) if d1 else ''
    nm = soup.select_one('.RaceName')
    m = re.search(r'(\d{1,2}):(\d{2})\s*発走', d1)
    if not m:
        return None, nm.get_text(strip=True) if nm else ''
    t = datetime(int(day[:4]), int(day[4:6]), int(day[6:]), int(m.group(1)), int(m.group(2)), tzinfo=JST)
    return t, (nm.get_text(strip=True) if nm else '')


def odds_now(rid):
    h = get(f'https://nar.netkeiba.com/api/api_get_nar_odds.html?race_id={rid}&type=1&action=update', 1.5)
    try:
        j = json.loads(h)
        rows = [{'馬番': int(k), '単勝': float(v['Odds']), '人気': int(v['Ninki'])}
                for k, v in (j.get('ary_odds') or {}).items()
                if str(v.get('Odds', '')).replace('.', '', 1).isdigit()]
        return pd.DataFrame(rows), j.get('odds_status', '')
    except Exception:
        return pd.DataFrame(), ''


# ---------- 記録 ----------
def predict():
    T = nankan_targets(TODAY)
    if T is None:
        print('レース一覧が読めませんでした'); sys.exit(1)
    if not T:
        print(f'今日（{TODAY}）は南関東の開催がありません。'); return
    for jo, rids in T.items():
        out_csv = f'{OUT}/{TODAY}_{JO[jo]}_オッズ.csv'
        if os.path.exists(out_csv):
            print(f'{JO[jo]}：記録済みです'); continue
        pt, name = post_time(rids[0], TODAY)
        if pt is None:
            print(f'{JO[jo]}：発走時刻が読めませんでした'); sys.exit(1)
        target = pt - timedelta(minutes=LEAD_MIN)
        print(f'{JO[jo]} {int(rids[0][-2:])}R〜{int(rids[-1][-2:])}R（1つ目は {pt:%H:%M} 発走）。記録は {target:%H:%M} ごろ')
        wait = (target - datetime.now(JST)).total_seconds()
        if wait > 0:
            print(f'{wait / 60:.0f}分待ちます...'); time.sleep(wait)
        if datetime.now(JST) > pt - timedelta(minutes=2):
            print('1つ目のレースの発走に間に合わないので、今日は記録しません'); continue
        rows, msg = [], [f'**{TODAY[:4]}-{TODAY[4:6]}-{TODAY[6:]} {JO[jo]} トリプル馬単**（{datetime.now(JST):%H:%M}の単勝オッズ・途中経過）', '']
        for k, rid in enumerate(rids, 1):
            for _ in range(5):                       # 読めないときは1分おきに5回まで読み直す
                o, st = odds_now(rid)
                if not o.empty:
                    break
                time.sleep(60)
            if o.empty:
                print(f'{rid}：オッズが読めませんでした'); sys.exit(1)
            o = o.sort_values('人気')
            _, nm = post_time(rid, TODAY) if k > 1 else (pt, name)
            o = o.assign(順番=k, race_id=rid, R=int(rid[-2:]), レース名=nm, 取得時刻=datetime.now(JST).strftime('%Y-%m-%d %H:%M'),
                         オッズの状態=st, 頭数=len(o))
            rows.append(o)
            msg.append(f'**{int(rid[-2:])}R {nm}**：' + '　'.join(f'{int(r.人気)}人気 {int(r.馬番)}番（{r.単勝:.1f}倍）'
                                                              for r in o.head(5).itertuples()))
        pd.concat(rows, ignore_index=True).to_csv(out_csv, index=False, encoding='utf-8-sig')
        msg += ['', '答え合わせは夜（22:30ごろ）に届きます。※お金はかけない記録です。']
        print('\n'.join(msg))
        notify(TODAY, '\n'.join(msg))


# ---------- 答え合わせ ----------
def official(day, jo):
    """地方競馬情報サイトのトリプル馬単の公式結果"""
    d = f'{day[:4]}%2f{day[4:6]}%2f{day[6:]}'
    h = get(f'https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/RefundMoneyList?k_raceDate={d}&k_babaCode={BABA[jo]}')
    if not h:
        return None
    i = h.find('id="lotoPos"')
    if i < 0:
        return None
    t = BeautifulSoup(h[i:i + 30000], 'html.parser').get_text(' | ', strip=True)
    m = re.search(r'組合せ[:：]\s*(\d+)-(\d+),\s*(\d+)-(\d+),\s*(\d+)-(\d+)', t)
    if not m:
        return None
    g = lambda pat: (to_int(re.search(pat, t).group(1)) if re.search(pat, t) else None)
    nums = [int(x) for x in m.groups()]
    return {'組番': [(nums[0], nums[1]), (nums[2], nums[3]), (nums[4], nums[5])],
            '払戻_10円': g(r'払戻金（1口10円あたり）\s*\|\s*([\d,]+)円'),
            '的中口数': g(r'的中口数\s*\|\s*([\d,]+)口'),
            '前回からのCO': g(r'前回からのキャリーオーバー\s*\|\s*([\d,]+)円'),
            '次回へのCO': g(r'次回へのキャリーオーバー\s*\|\s*([\d,]+)円'),
            '発売金額': g(r'発売金額（1口10円）\s*\|\s*([\d,]+)円')}


def settle():
    log = pd.read_csv(LOG, dtype={'date': str}) if os.path.exists(LOG) else pd.DataFrame()
    done = set(zip(log['date'], log['競馬場'])) if len(log) else set()
    for f in sorted(os.listdir(OUT)):
        m = re.match(r'(\d{8})_(\S+?)_オッズ\.csv', f)
        if not m or (m.group(1), m.group(2)) in done:
            continue
        day, place = m.group(1), m.group(2)
        jo = {v: k for k, v in JO.items()}[place]
        res = official(day, jo)
        if not res:
            print(f'{day} {place}：まだ結果が出ていません'); continue
        snap = pd.read_csv(f'{OUT}/{f}')
        legs = []
        for k, (a, b) in enumerate(res['組番'], 1):
            s = snap[snap['順番'] == k]
            pop = dict(zip(s['馬番'], s['人気']))
            legs.append({'1着': a, '2着': b, '1着人気': pop.get(a, 99), '2着人気': pop.get(b, 99), '頭数': len(s)})
        pay = res['払戻_10円'] or 0
        row = {'date': day, '競馬場': place, '組番': ', '.join(f'{l["1着"]}-{l["2着"]}' for l in legs),
               '記録時の人気': ', '.join(f'{l["1着人気"]}-{l["2着人気"]}' for l in legs),
               '払戻(10円)': pay, '的中口数': res['的中口数'], '前回からのCO': res['前回からのCO'], '次回へのCO': res['次回へのCO']}
        hits = []
        for name, (A, B) in STRATS.items():
            pts = int(np.prod([leg_points(A, B, l['頭数']) for l in legs]))
            hit = all(l['1着人気'] in A and l['2着人気'] in B for l in legs)
            row[f'{name}_点'] = pts
            row[f'{name}_払戻'] = pay if (hit and res['的中口数']) else 0
            if hit:
                hits.append(name)
        log = pd.concat([log, pd.DataFrame([row])], ignore_index=True)
        msg = (f'**{day[:4]}-{day[4:6]}-{day[6:]} {place} トリプル馬単の答え合わせ**\n\n'
               f'結果 {row["組番"]}（記録時の人気 {row["記録時の人気"]}）／払戻（10円あたり） '
               + (f'{pay:,}円' if res['的中口数'] else '的中なし（キャリーオーバー）')
               + '\n\n' + ('当たっていた買い方：' + '、'.join(hits) if hits else '記録している買い方はどれも外れ'))
        print(msg)
        notify(day, msg)
    if len(log):
        log.to_csv(LOG, index=False, encoding='utf-8-sig')
    write_report(log)


def write_report(log):
    L = ['# 南関東 トリプル馬単の記録（お金はかけない記録）', '', f'更新：{datetime.now(JST):%Y-%m-%d %H:%M}', '']
    if len(log):
        L += [f'## 買い方ごとの成績（{log["date"].min()}〜{log["date"].max()}・{len(log)}回・1点10円）', '',
              '| 買い方 | 平均点数 | 的中 | 投資 | 払戻 | 回収率 |', '|---|---|---|---|---|---|']
        for name in STRATS:
            cost = (log[f'{name}_点'] * 10).sum()
            ret = log[f'{name}_払戻'].sum()
            L.append(f'| {name} | {log[f"{name}_点"].mean():.0f} | {(log[f"{name}_払戻"] > 0).sum()} | {cost:,.0f}円 | '
                     f'{ret:,.0f}円 | {ret / cost * 100 if cost else 0:.0f}% |')
        L += ['', '## 回ごと（新しい順）', '', '| 日付 | 競馬場 | 結果 | 記録時の人気 | 払戻（10円） |', '|---|---|---|---|---|']
        for _, r in log.sort_values('date', ascending=False).head(30).iterrows():
            p = f'{int(r["払戻(10円)"]):,}円' if r['的中口数'] else 'キャリーオーバー'
            L.append(f'| {r["date"]} | {r["競馬場"]} | {r["組番"]} | {r["記録時の人気"]} | {p} |')
    else:
        L += ['まだ記録がありません。']
    L += ['', f'※人気は1つ目のレースの発走{LEAD_MIN}分前の単勝オッズ（途中経過）で決めています。払戻は地方競馬情報サイトの公式の値です。']
    open(REPORT, 'w', encoding='utf-8').write('\n'.join(L) + '\n')
    print('成績表（report_triple.md）を更新しました')


if MODE == 'predict':
    predict()
elif MODE == 'settle':
    settle()
elif MODE == 'check':                 # 動作確認だけ（記録はしない）
    for d in [TODAY, (NOW + timedelta(days=1)).strftime('%Y%m%d')]:
        T = nankan_targets(d)
        print(d, '対象：', {JO[k]: v for k, v in (T or {}).items()})
        for jo, rids in (T or {}).items():
            pt, nm = post_time(rids[0], d)
            print('  1つ目の発走', pt, nm)
            o, st = odds_now(rids[0])
            print('  オッズ', st, len(o), o.head(3).to_dict('records'))
    print('公式結果（12/11 船橋）', official('20261211', '43'))
else:
    print('使い方：python triple_auto.py predict｜settle')
