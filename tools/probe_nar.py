import re, requests
from bs4 import BeautifulSoup
S = requests.Session(); S.headers['User-Agent'] = 'Mozilla/5.0 (personal research, low rate)'
for d, b in [('2026/12/11', 19), ('2026/12/10', 19)]:
    u = f'https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/RefundMoneyList?k_raceDate={d.replace("/", "%2f")}&k_babaCode={b}'
    r = S.get(u, timeout=30); t = r.content.decode('utf-8', errors='replace')
    i = t.find('id="lotoPos"')
    print('\n===', r.status_code, u, i)
    if i >= 0:
        seg = t[i:i+5000]
        print('TEXT:', BeautifulSoup(seg, 'html.parser').get_text(' | ', strip=True)[:1200])
        print('RAW:', re.sub(r'\s+', ' ', seg)[:2500])
