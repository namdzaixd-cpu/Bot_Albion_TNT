"""Regression tests cho các lỗi tìm ra trong audit toàn dự án."""
import asyncio


def test_every_extension_is_importable():
    import importlib

    import main

    for name in main.EXTENSIONS:
        assert hasattr(importlib.import_module(name), "setup"), name


def test_overwrite_template_view_has_confirm_button():
    from cogs.massing import ConfirmOverwriteTemplateView

    async def build():
        view = ConfirmOverwriteTemplateView("a", "a", {})
        return [child.label for child in view.children]

    labels = asyncio.run(build())
    assert any("Ghi đè" in label for label in labels)
    assert any("Hủy" in label for label in labels)


def test_weekly_clear_wait_survives_restart():
    from cogs.massing import WEEKLY_CLEAR_SECONDS, weekly_clear_wait

    assert weekly_clear_wait(1000, 1000) == WEEKLY_CLEAR_SECONDS
    assert weekly_clear_wait(1000, 1000 + 3 * 86400) == 4 * 86400
    assert weekly_clear_wait(1000, 1000 + 30 * 86400) == 0
