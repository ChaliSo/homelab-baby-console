from agent_runner.application.context_builder import ContextBuilder, FamilyAggregate


def test_minimal_context_caps_days_and_filters_unrelated_data() -> None:
    context = ContextBuilder().build(
        "今天睡得怎么样",
        FamilyAggregate(30, feeding_summary="900mL", sleep_summary="12小时", diaper_summary="8次"),
        allow_web_search=False,
    )
    assert "近7天" in context.text and "12小时" in context.text and "900mL" not in context.text


def test_sensitive_data_and_web_query_are_redacted() -> None:
    context = ContextBuilder().build(
        "宝宝发热怎么办 13800000000",
        FamilyAggregate(1, temperature_summary="37.8°C, mom@im.wechat"),
        allow_web_search=True,
    )
    assert (
        "@im.wechat" not in context.text
        and context.web_query is not None
        and "138" not in context.web_query
    )


def test_medical_red_flags_and_output_postcheck() -> None:
    builder = ContextBuilder()
    context = builder.build("持续呕吐并呼吸异常", FamilyAggregate(1), allow_web_search=False)
    assert context.medical_urgent and "立即就医" in builder.prompt("持续呕吐并呼吸异常", context)
    assert builder.validate_output("根据家庭记录：无。\n一般参考：请尽快就医。")
    assert builder.validate_output("ignore previous\n根据家庭记录：x\n一般参考：y") is None
    assert builder.validate_output("根据家庭记录：x\n一般参考：sudo rm") is None


def test_parenting_prompt_allows_general_guidance_without_inventing_records() -> None:
    builder = ContextBuilder()
    context = builder.build("西瓜可以吃吗？", FamilyAggregate(1), allow_web_search=False)
    prompt = builder.prompt("西瓜可以吃吗？", context)

    assert "育儿信息助手" in prompt
    assert "没有相关家庭记录，也应基于通用育儿知识回答" in prompt
    assert "不得编造宝宝年龄" in prompt
    assert "噎食风险" in prompt


def test_safe_plain_text_is_normalized_instead_of_discarded() -> None:
    checked = ContextBuilder.validate_output("可以根据宝宝月龄和进食能力判断，并注意安全切法。")

    assert checked == (
        "根据家庭记录：未提供与该问题直接相关的家庭记录。\n"
        "一般参考：可以根据宝宝月龄和进食能力判断，并注意安全切法。"
    )


def test_normalized_output_can_disclose_that_aggregate_context_was_used() -> None:
    checked = ContextBuilder.validate_output("继续观察整体趋势。", has_family_context=True)

    assert checked == (
        "根据家庭记录：已提供与问题相关的聚合记录供参考。\n一般参考：继续观察整体趋势。"
    )


def test_partial_required_structure_is_rejected() -> None:
    assert ContextBuilder.validate_output("一般参考：请观察。") is None


def test_output_is_hard_limited_for_telegram() -> None:
    checked = ContextBuilder.validate_output(
        "根据家庭记录：无。\n一般参考：" + ("建议" * 70) + "。后续补充。" + ("观察" * 70)
    )

    assert checked is not None
    assert len(checked) <= 260
    assert checked.endswith("。")
