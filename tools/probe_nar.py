# 一時的な確認用：南関東のページがGitHubから読めるか調べる
import re, requests, json
S = requests.Session(); S.headers['User-Agent'] = 'Mozilla/5.0 (personal research, low rate)'
def show(url, n=600, pat=None):
    try:
        r = S.get(url, timeout=30)
        t = r.content.decode('utf-8', errors='replace')
        print(f'\n=== {r.status_code} {len(t)} {url}')
        if pat:
            for m in re.finditer(pat, t):
                print('  ', t[max(0, m.start()-150):m.end()+250].replace('\n', ' ')[:420]); break
        else:
            print(t[:n].replace('\n', ' '))
        return t
    except Exception as e:
        print('ERR', url, e)
for d in ['20261211', '20261214']:
    t = show(f'https://nar.netkeiba.com/top/race_list_sub.html?kaisai_date={d}', pat=r'race_id=\d{12}')
    if t:
        ids = sorted(set(re.findall(r'race_id=(\d{12})', t)))
        print(d, [i for i in ids if i[4:6] in ('42','43','44','45')][-14:])
        print('times:', re.findall(r'(\d{1,2}:\d{2})', t)[:20])
rid = None
t = S.get('https://nar.netkeiba.com/top/race_list_sub.html?kaisai_date=20261211').text
ids = sorted(set(i for i in re.findall(r'race_id=(\d{12})', t) if i[4:6] in ('42','43','44','45')))
rid = ids[-1] if ids else '202645101610'
print('use', rid)
show(f'https://nar.netkeiba.com/race/shutuba.html?race_id={rid}', pat=r'発走')
show(f'https://nar.netkeiba.com/race/shutuba.html?race_id={rid}', pat=r'Odds|odds_')
show(f'https://nar.netkeiba.com/api/api_get_nar_odds.html?race_id={rid}&type=1&action=update', 800)
show(f'https://nar.netkeiba.com/api/api_get_jra_odds.html?race_id={rid}&type=1&action=update', 800)
show(f'https://nar.netkeiba.com/odds/index.html?type=b1&race_id={rid}', pat=r'単勝')
show(f'https://nar.netkeiba.com/race/result.html?race_id={rid}', pat=r'Umatan')
show('https://www.nankankeiba.com/jyusyosiki_result/00000000.do?month=alltuki&jo=alljo', 300)
show('https://www.spat4.jp/keiba/pc', 300)
show(f'https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/RefundMoneyList?k_raceDate=2026%2f12%2f11&k_babaCode={int(rid[4:6])-21}', pat=r'トリプル|重勝|馬単')
