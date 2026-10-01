import pytest

from app.services.ai_corrector import correct_text


@pytest.mark.asyncio
async def test_falls_back_for_common_english_errors():
    result = await correct_text(
        "I recieved my assigment tomorow.",
        "general",
        "English",
        [],
        use_local_model=False,
    )

    assert "received" in result.corrected.lower()
    assert "assignment" in result.corrected.lower()
    assert "tomorrow" in result.corrected.lower()
    assert result.total_errors >= 3


@pytest.mark.asyncio
async def test_programming_mode_repairs_common_code_issues():
    result = await correct_text(
        "if x = 5:\n    print(\"hi\"\n",
        "programming",
        "English",
        [],
        use_local_model=False,
    )

    assert "==" in result.corrected
    assert "print(\"hi\")" in result.corrected
