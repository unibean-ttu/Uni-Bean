"""回答重點與條件應保留，原文和其他文件放在來源，不能整段貼進回答。"""
from importlib import import_module

import pytest
from fastapi.testclient import TestClient

m = import_module('02_後端服務.main')
s = import_module('02_後端服務.answer_summary')
cards = import_module('02_後端服務.topic_knowledge')


def document(text, title='大同大學證明文件申請辦法'):
    return {'id': 'concise', 'title': title, 'text': text, 'summary': text[:240],
            'url': 'https://reg.ttu.edu.tw/p/405-1032-123.php', 'source': '註冊課務組',
            'source_code': 'SEED-02', 'label': '', 'date': None}


def test_answer_focuses_on_required_documents_not_regulation_history():
    text = ('民國94年7月26日 行政會議通過 ' + '本校為提供多元服務，特訂定本辦法。' * 10
            + '申請文件：須備妥申請書及學生證影本。'
            + '申請人須在公告期限內繳回註冊組。' + '本辦法經行政會議通過後施行。' * 10)
    result = m.answer_from_sources('申請需要準備哪些文件', [document(text)])
    assert '申請書及學生證影本' in result['answer']
    assert len(result['answer']) < 220
    assert '行政會議' not in result['answer'] and '原文段落' not in result['answer']
    assert '另找到' not in result['answer'] and result['steps'] == []
    assert result['sources'][0]['url'] == document(text)['url']
    assert result['sources'][0]['excerpt']
    assert result['verified_by_school'] is False


def test_eligibility_keeps_exceptions_and_does_not_mix_fee():
    text = ('申請資格為本校在校學生，限前學期成績達八十分者。'
            '但休學期間不得申請。'
            '本獎學金每學期發給一萬元。'
            '本要點經行政會議通過後實施。')
    result = s.concise_summary('申請資格是什麼', text, limit=80)
    assert '限前學期成績達八十分者' in result
    assert '休學期間不得申請' in result
    assert '一萬元' not in result


def test_overlong_clause_is_not_cut_before_qualification():
    text = '本校學生可申請' + '相關項目及資料' * 40 + '，但休學期間不得申請。'
    assert s.concise_summary('申請資格', text) is None
    result = m.answer_from_sources('申請資格', [document(text)])
    assert '本校學生可申請' not in result['answer']
    assert result['sources']


def test_approval_requirement_is_not_mistaken_for_revision_history():
    text = '申請須經系務會議審議通過，未核准前不得執行。'
    assert '未核准前不得執行' in s.concise_summary('申請條件', text)


def test_hours_table_is_readable_and_keeps_holiday_notice():
    text = ('圖書館開館時間暨閱覽須知 週一 ～ 週五 MON~FRI 週六 SAT '
            '輕食區(二樓) 2F 8:00~20:00 9:00~17:00 '
            '閱覽室(二樓) 2F 8:10~21:00 9:10~18:00 '
            '書庫(三樓) 3F 8:10~20:30 9:10~17:30 '
            '連續假日及寒暑假之開放時間，將依學校規定，另行公告。')
    result = s.concise_summary('圖書館開放時間', text)
    assert '閱覽室：週一至週五 8:10~21:00、週六 9:10~18:00' in result
    assert '寒暑假及連假' in result
    assert 'MON~FRI' not in result and len(result) <= 220


def test_unknown_table_layout_does_not_invent_weekday_columns():
    text = '閱覽室(二樓) 2F 8:10~21:00 9:10~18:00'
    assert s._hours_summary('圖書館開放時間', text) is None


def test_long_card_answers_question_without_unrelated_return_to_school():
    result = cards.topic_answer('休學要準備什麼文件', 'registration')
    assert len(result['summary']) <= 220
    assert '休學申請書' in result['summary']
    assert '復學須填寫' not in result['summary']


def test_generic_scholarship_eligibility_asks_which_program():
    docs = [document('本校在校學生可申請；休學期間不得申請。' * 8, title)
            for title in ['品學兼優獎學金實施要點', '考取證照獎學金實施要點']]
    result = m.answer_from_sources('獎學金申請資格是什麼', docs)
    assert result['status'] == 'needs_clarification'
    assert '哪一項' in result['answer'] and result['sources']
    specific = m.answer_from_sources('品學兼優獎學金申請資格是什麼', docs)
    assert specific['evidence_status'] == 'body_summary'


@pytest.mark.parametrize('question,title', [
    ('資工系修業規定', '大同大學媒體設計學系學士班修業規定'),
    ('校外住宿租金補貼怎麼申請', '大專校院學生校內住宿補貼計畫'),
    ('校外住宿租金補貼怎麼申請', '大同大學學生代表學校參加校外活動經費支用標準'),
])
def test_short_answer_does_not_use_wrong_department_or_housing(question, title):
    assert not m._title_relevant(question, title)


def test_api_preserves_summary_and_sources(monkeypatch):
    text = ('須備妥申請書及學生證影本，繳至註冊組辦理。' * 12)
    monkeypatch.setattr(m, '_search_unknown', lambda question, role: m.answer_from_sources(question, [document(text)], role))
    result = TestClient(m.app).post('/api/chat', json={'question': '測試文件內容重點'}).json()
    assert result['summary'] == '須備妥申請書及學生證影本，繳至註冊組辦理。'
    assert result['details'] == text
    assert len(result['answer']) <= 220 and result['sources']


def test_multiple_regulation_versions_are_not_pasted_as_an_answer():
    text = ('大學部學士班修業規定（110學年度起入學適用）。'
            '大學部學士班修業規定（104至109學年度入學適用）。' * 4)
    result = m.answer_from_sources('資工系修業規定', [document(text, '資訊工程學系（所）｜修業規定')])
    assert result['status'] == 'needs_clarification'
    assert '入學學年度' in result['answer'] and len(result['answer']) < 80


def test_rent_subsidy_does_not_fall_back_to_dorm_application(monkeypatch):
    monkeypatch.setattr(m.store, 'search', lambda *args, **kwargs: [])
    response = m._answer(m.ChatRequest(question='校外住宿租金補貼怎麼申請'))
    assert response['status'] == 'no_evidence'
    assert '床位' not in response['answer']


def test_excerpt_belongs_to_the_document_that_supports_the_answer():
    title_only = document('', '證明文件申請公告')
    body = document('須備妥申請書及學生證影本，繳至註冊組辦理。' * 10)
    body['url'] = 'https://reg.ttu.edu.tw/p/405-1032-456.php'
    result = m.answer_from_sources('申請需要哪些文件', [title_only, body])
    assert result['sources'][0]['url'] == body['url']
    assert '申請書' in result['sources'][0]['excerpt']


def ask_brief(question, role='student', context=None):
    result = TestClient(m.app).post('/api/chat', json={'question': question, 'role': role, 'context': context or []})
    assert result.status_code == 200
    return result.json()


@pytest.mark.parametrize('question,role,expected', [
    ('如何申請休學', 'student', '完成離校會簽'),
    ('成績單怎麼申請', 'student', '校園資訊系統'),
    ('成績單怎麼申請', 'alumni', '校友資訊系統'),
    ('圖書館借閱期限是幾天', 'student', '期限一個月'),
    ('我從資工系轉入事資系，需要準備什麼文件？', 'student', '歷年成績單'),
])
def test_common_questions_lead_with_a_short_direct_answer(question, role, expected):
    result = ask_brief(question, role)
    assert expected in result['summary']
    assert len(result['summary']) <= 70
    assert '依註冊課務組' not in result['summary'] and '依《' not in result['summary']
    assert result['sources'] and result['details']


def test_leave_process_does_not_stack_duration_deadline_and_reinstatement():
    result = ask_brief('休學怎麼辦理')
    assert all(word not in result['summary'] for word in ['期末考', '二學年', '復學', '20歲'])
    assert result['steps'] and result['tip']  # 完整步驟和版本提醒仍可展開查看


def test_qualification_points_keep_all_course_alternatives_and_interview():
    result = ask_brief('115學年度轉入資訊工程學系需要什麼條件？')
    assert len(result['summary']) < 50
    points = ' '.join(result['key_points'])
    assert all(word in points for word in ['I1251', 'I1261', 'I1252', 'I1262', '及格', '面談'])


def test_deadline_focuses_on_current_semester_and_retains_other_dates_in_details(monkeypatch):
    import datetime as dt
    monkeypatch.setattr(m.academic_calendar, '_today', lambda: dt.date(2026, 12, 10))
    result = ask_brief('休學申請截止日是哪天？')
    assert '115/12/18' in result['summary'] and '116/6/4' not in result['summary']
    assert '上學期' in result['summary'] and len(result['summary']) < 100
    assert '116/6/4' in result['details']


def test_semester_followup_reuses_course_question(monkeypatch):
    import datetime as dt
    monkeypatch.setattr(m.academic_calendar, '_today', lambda: dt.date(2026, 12, 10))
    result = ask_brief('下學期', context=[{'question': '選課時間怎麼查？', 'topic': 'course'}])
    assert result['evidence_status'] == 'official_calendar'
    assert result['inherited_context'] is True
    assert '下學期' in result['summary']
    assert any('116/1/19' in p for p in result['key_points'])
    assert all('115/8/6' not in p for p in result['key_points'])


def test_course_dates_do_not_mix_next_semester_initial_selection(monkeypatch):
    import datetime as dt
    monkeypatch.setattr(m.academic_calendar, '_today', lambda: dt.date(2026, 12, 10))
    result = ask_brief('選課時間怎麼查？')
    assert result['summary'] == '115學年度上學期的選課時段已結束。'
    assert result['key_points'] == []
    assert '下學期選課' in result['next'][0]


def test_all_semesters_remain_available_when_requested(monkeypatch):
    import datetime as dt
    monkeypatch.setattr(m.academic_calendar, '_today', lambda: dt.date(2026, 12, 10))
    result = ask_brief('全年休學截止日')
    visible = result['summary'] + ' '.join(result['key_points'])
    assert '115/12/18' in visible and '116/6/4' in visible


def test_english_threshold_leads_with_test_requirement_not_registration():
    text = ('第二條 本校學士班學生，在校期間須通過本校認可之英文能力檢定，始得畢業。'
            '第三條 本校學士班學生於畢業前須通過多益450分、全民英檢中級初試或其他等同程度之英檢（對照標準另訂，並得依實際情況調整之）。'
            '凡通過上述校外英文能力檢定者，須持成績單正本及影本至外文教學組辦理登錄手續，經審核認可後，即符合英文畢業規定。'
            '選修並通過本校開設之EMI課程且取得E1等級證書，持該證書至外文教學組辦理登錄手續，即符合英文畢業規定。')
    response = m.answer_from_sources('英文畢業門檻怎麼查', [document(text, '大同大學學士班英文畢業規定及輔導辦法')])
    result = s.present_reply('英文畢業門檻怎麼查', response)
    assert '多益450分' in result['summary'] and '全民英檢中級初試' in result['summary']
    assert '其他等同程度' in result['summary']
    assert '登錄手續' not in result['summary'] and len(result['summary']) <= 110
    assert '登錄手續' in result['details']
