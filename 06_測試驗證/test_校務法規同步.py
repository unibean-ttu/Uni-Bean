"""2026-12-10 校務法規系統（tturule.ttu.edu.tw）同步：解析、分段、主機限制、首頁公告排除法規。不連外網。"""
import importlib

rs = importlib.import_module('02_後端服務.rule_sync')
m = importlib.import_module('02_後端服務.main')

RULE_HTML = """<html><body><div><table class="bg"><tr></tr><tr><td>綜合性法規 教務處</td>
<td class="main"><span>大同大學學生轉系辦法</span><br/><a href="index.php?unit=A1100">回上一頁</a><br/>
<a href="ruledl.php?rid=25&Seq=24">民國95年3月7日&nbsp;行政會議修正通過</a><br/>
民國107年11月15日 行政會議修正通過<br/>
第一條\t本校為辦理學生轉系事宜，依據「大同大學學則」特訂定本辦法。<br/>
第二條\t本校各學系在學學生，修業滿一學年以上者，得轉系或同系轉組。<br/>
學生在休學期間內無論具備任何理由，均不准轉系。<br/>
第三條\t申請轉系學生，應於本校公告期限內備妥申請書、歷年成績單向註冊組提出申請。<br/>
<table><tr><td><b>附件檔案：</b><br/>轉系辦法.odt <a href="ruledl.php?rid=25&Seq=3081"><img src="images/download.gif" alt="按此鈕下載附件檔案"/></a></td></tr></table>
</td></tr></table></div></body></html>"""

PDF_ONLY_HTML = """<html><body><table><tr><td class="main">大同大學校訂共同必修科目及學分<br/>回上一頁<br/>
民國114年6月6日 教務會議修正通過<br/>(詳見附檔)<br/><table><tr><td><b>附件檔案：</b><br/>
共同必修.pdf <a href="ruledl.php?rid=100&Seq=4284"><img alt="按此鈕下載附件檔案" src="x.gif"/></a></td></tr></table>
</td></tr></table></body></html>"""


def test_parse_rule_strips_history_and_keeps_articles():
    p = rs.parse_rule(RULE_HTML)
    assert p['title'] == '大同大學學生轉系辦法'
    assert p['date'] == '2018-11-15'  # 民國 107 年 11 月 15 日，取最新一次
    assert p['history_count'] == 2
    assert p['body'].startswith('第一條')
    assert '行政會議' not in p['body'] and '回上一頁' not in p['body'] and '附件' not in p['body']
    # 條目內換行接回同一段
    assert '同系轉組。學生在休學期間' in p['body']
    assert [a['name'] for a in p['attachments']] == ['轉系辦法.odt']


def test_pdf_only_rule_has_no_body_but_lists_pdf():
    p = rs.parse_rule(PDF_ONLY_HTML)
    assert p['body'] == ''
    assert p['attachments'][0]['name'].endswith('.pdf')
    assert p['attachments'][0]['url'] == 'https://tturule.ttu.edu.tw/rulelist/ruledl.php?rid=100&Seq=4284'


def test_long_rule_is_split_with_article_ranges():
    body = '\n'.join(f'第{n}條 ' + '本校學生應依規定辦理各項學籍與修業事務。' * 12 for n in
                     ['一', '二', '三', '四', '五', '六', '七', '八', '九', '十'])
    parsed = {'title': '大同大學學則', 'date': '2026-06-15', 'body': body}
    items = rs.build_items({'rid': '44', 'title': '大同大學學則',
                            'url': 'https://tturule.ttu.edu.tw/rulelist/showcontent.php?rid=44'}, parsed, '教務處')
    assert len(items) > 1
    assert items[0]['url'].endswith('rid=44') and items[1]['url'].endswith('rid=44#p2')
    assert items[0]['title'].startswith('大同大學學則（第一條至')
    assert all(len(i['text']) <= rs.CHUNK_CHARS + 200 for i in items)
    assert all(i['label'] == 'rule' and i['source'] == '校務法規系統（教務處）' for i in items)
    assert len({i['id'] for i in items}) == len(items)
    # 每一條都完整落在某一段，沒有遺漏
    joined = '\n'.join(i['text'] for i in items)
    assert joined.count('第十條') == 1


def test_only_rule_host_allowed():
    assert rs.allowed('https://tturule.ttu.edu.tw/rulelist/showcontent.php?rid=1')
    assert not rs.allowed('https://reg.ttu.edu.tw/')
    assert not rs.allowed('https://tturule.ttu.edu.tw.evil.com/x')
    assert not rs.allowed('http://tturule.ttu.edu.tw/rulelist/')


def test_rules_do_not_appear_in_home_announcements(tmp_path):
    store = m.Store(tmp_path / 't.sqlite3')
    store.save_batch([
        {'id': 'r1', 'title': '大同大學學則（第一條至第七條）', 'url': 'https://tturule.ttu.edu.tw/rulelist/showcontent.php?rid=44',
         'source': '校務法規系統（教務處）', 'source_code': 'SEED-07', 'label': 'rule', 'date': '2099-01-01',
         'summary': '學則', 'text': '第一條 本校依據大學法訂定學則，學生修業年限與畢業學分依本學則辦理。'},
        {'id': 'n1', 'title': '115-1 期末教學評量公告', 'url': 'https://reg.ttu.edu.tw/p/406-1032-1.php',
         'source': '註冊課務組（註冊）', 'source_code': 'SEED-02', 'label': 'campus', 'date': '2026-12-01',
         'summary': '評量', 'text': '請同學上網填寫期末教學評量。'},
    ])
    assert [i['id'] for i in store.latest(10)] == ['n1']
    # 但仍可被檢索
    assert any(r['id'] == 'r1' for r in store.search('學則 修業年限 畢業學分', limit=5))
