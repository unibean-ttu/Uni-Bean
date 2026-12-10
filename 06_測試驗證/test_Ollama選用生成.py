"""選用 Ollama：只在非規章題使用，且輸出須通過把關（不連線，以假回應測試）。"""
import importlib

m = importlib.import_module('02_後端服務.main')
q = importlib.import_module('02_後端服務.quality')

DOC = [{'title': '大同大學公立收費 112學年度起每生補助學費1.5萬元',
        'text': '大同大學補助全校學生學費，每人每年1.5萬元，加上教育部補助3.5萬元，一年可獲補助5萬元學雜費。'}]


def test_grounded_text_accepts_numbers_from_evidence():
    text = '112學年度起每生補助1.5萬元，加上教育部3.5萬元，一年共5萬元。'
    assert m.grounded_llm_text(text, DOC) == text


def test_grounded_text_rejects_unknown_numbers_and_refusals():
    assert m.grounded_llm_text('每生補助2萬元。', DOC) is None
    assert m.grounded_llm_text('摘錄內容與問題無關。', DOC) is None
    assert m.grounded_llm_text('無法從目前來源核實。', DOC) is None
    assert m.grounded_llm_text(None, DOC) is None


def test_regulation_and_year_questions_never_use_llm():
    for question in ('114學年度的修業規定可用在115學年度嗎', '資訊經營學系修業規定在哪裡', '轉系辦法有哪些'):
        assert q.assess_evidence(question, [], 'student')['needs_exact_rules'], question


def test_generic_rule_word_is_not_title_relevance():
    assert not m._title_relevant('資訊經營學系修業規定在哪裡', '內政部116年上半年役男申請服一般替代役甄選作業規定')


def test_llm_disabled_by_default(monkeypatch):
    monkeypatch.delenv('UNIBEAN_USE_OLLAMA', raising=False)
    assert m.ollama_answer('大同大學公立收費學費補助多少？', DOC) is None
