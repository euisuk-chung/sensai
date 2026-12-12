"""채점: 정해지는 것은 코드가, 그 밖에는 모델이 하고 근거를 코드가 확인한다."""

from sensai import grading
from sensai.grading import Grading


def test_exact_and_empty_answers_are_graded_by_code():
    assert grading.by_code("이름과 인자", " 이름과  인자. ").result == "정답"
    assert grading.by_code("이름과 인자", "  ").result == "오답"
    assert grading.by_code("이름과 인자", "함수의 결과") is None


def test_model_grade_counts_only_when_its_quote_is_real(ws):
    expected, explanation = "애플리케이션이 실행한다", "모델은 요청만 만들고 실행은 애플리케이션이 맡는다."
    real = lambda *_: (Grading(correct=False, quote="실행은 애플리케이션이 맡는다", reason="반대로 답했다"), "test:model")
    made_up = lambda *_: (Grading(correct=True, quote="모델이 직접 실행해도 된다", reason="맞다"), "test:model")

    def broken(*_):
        raise RuntimeError("no model")

    graded = grading.grade(ws, "누가 실행하는가?", expected, explanation, "모델이 한다", ask=real)
    assert (graded.result, graded.by, graded.model) == ("오답", "model", "test:model") and graded.quote
    assert grading.grade(ws, "누가?", expected, explanation, "앱이 한다", ask=made_up).result == "미채점"
    assert grading.grade(ws, "누가?", expected, explanation, "앱이 한다", ask=broken).result == "미채점"
    assert grading.grade(ws, "누가?", expected, explanation, "애플리케이션이 실행한다", ask=broken).by == "code"


def test_exact_match_preserves_mathematical_and_language_distinctions():
    for expected, answer in [("1.5", "15"), ("x(y)", "xy"), ("mW", "MW"), ("a b", "ab"), ("n!", "n")]:
        assert grading.by_code(expected, answer) is None
    assert not grading.quote_found("정답은 15입니다", "정답은 1.5입니다")
    assert grading.by_code("정답입니다.", "정답입니다").result == grading.RIGHT


def test_incomplete_question_does_not_grade_or_call_the_model(ws):
    def unavailable(*args):
        raise AssertionError("모델을 호출하면 안 됩니다")

    assert grading.grade(ws, "문제", "", "설명", "답", ask=unavailable).by == "code"
    assert grading.grade(ws, "문제", "답", "", "답", ask=unavailable).result == grading.UNGRADED


def test_spoken_decimal_must_match_every_digit_and_sign():
    for expected, answer in [("1.5", "일 점 오"), ("0.05", "영점공오"), ("-2.5", "마이너스 이 점 오")]:
        assert grading.by_code(expected, answer).result == grading.RIGHT
    for answer in ["십오", "일 점 영오", "마이너스 일 점 오", "일 점 오 배", "15", "일점오가 아님"]:
        assert grading.by_code("1.5", answer) is None
