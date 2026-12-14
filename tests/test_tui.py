"""Full-screen app, driven headless with Textual's test pilot."""
import asyncio

import pytest

pytest.importorskip("cadquery")
pytest.importorskip("textual")

from textual.widgets import TabbedContent

from coilcad import assistant, tui


@pytest.fixture(autouse=True)
def _tmp_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(assistant, "PROJECT_DIR", tmp_path)


async def _wait(pilot, cond, tries=50):
    for _ in range(tries):
        await pilot.pause(0.1)
        if cond():
            return True
    return False


def test_slash_set_and_tabs():
    async def go():
        app = tui.CoilApp(offline=True)
        async with app.run_test(size=(140, 44)) as pilot:
            app.query_one("#prompt").value = "/set turns=14 pitch=1.2mm"
            await pilot.press("enter")
            assert await _wait(pilot, lambda: len(app.session.history) == 2)
            assert app.session.coil.turns == 14
            await pilot.press("f4")
            assert app.query_one(TabbedContent).active == "tab-target"
            await pilot.press("ctrl+t")
            assert app.query_one(TabbedContent).active == "tab-verify"
            await pilot.press("alt+1")
            assert app.query_one(TabbedContent).active == "tab-chat"
            await pilot.press("alt+2")
            assert app.query_one(TabbedContent).active == "tab-design"
            assert app.query_one("#f_turns").value == "14"   # form follows the design
            await pilot.press("ctrl+z")
            await pilot.pause()
            assert app.session.coil.turns == 12
    asyncio.run(go())


def test_target_tab_search_and_apply():
    async def go():
        app = tui.CoilApp(offline=True)
        async with app.run_test(size=(140, 44)) as pilot:
            await pilot.press("f4")
            await pilot.click("#b_search")
            await pilot.pause()
            assert app.last_target[0]["status"] == "ok"
            await pilot.click("#b_tapply")
            assert await _wait(pilot, lambda: len(app.session.history) == 2)
            assert app.session.coil.turns == 16
    asyncio.run(go())


def test_live_view_file_follows_design(monkeypatch):
    import json
    started = []

    class FakeProc:
        def poll(self):
            return None

        def terminate(self):
            pass

    monkeypatch.setattr(tui.subprocess, "Popen", lambda *a, **k: started.append(a) or FakeProc())

    async def go():
        app = tui.CoilApp(offline=True)
        async with app.run_test(size=(140, 44)) as pilot:
            await pilot.press("ctrl+o")
            await pilot.pause()
            assert len(started) == 1
            path = app.session.dir / "live_view.json"
            assert json.loads(path.read_text())["turns"] == 12
            app.query_one("#prompt").value = "/set turns=14"
            await pilot.press("enter")
            assert await _wait(pilot, lambda: json.loads(path.read_text())["turns"] == 14)
            await pilot.press("ctrl+o")          # second press does not open a second window
            await pilot.pause()
            assert len(started) == 1
    asyncio.run(go())


def test_settings_screen_turns_chat_on(monkeypatch, tmp_path):
    from coilcad import llm
    monkeypatch.setattr(llm, "CONFIG_PATH", tmp_path / "config.json")
    for var in ("MISTRAL_API_KEY", "LLM_API_KEY", "MISTRAL_MODEL"):
        monkeypatch.delenv(var, raising=False)

    async def go():
        app = tui.CoilApp()
        async with app.run_test(size=(140, 44)) as pilot:
            assert app.session.cfg is None                 # no key: chat off
            await pilot.press("ctrl+e")
            await pilot.pause()
            screen = app.screen
            screen.query_one("#s_model").value = "mistral-small-2603"
            screen.query_one("#s_key").value = "test-key"
            await pilot.click("#s_apply")
            await pilot.pause()
            assert app.session.cfg is not None
            assert app.session.cfg.model == "mistral-small-2603"
            saved = (tmp_path / "config.json").read_text()
            assert "mistral-small-2603" in saved and "test-key" not in saved  # key not saved by default
            app.query_one("#prompt").value = "/model mistral-medium-latest"
            await pilot.press("enter")
            await pilot.pause()
            assert app.session.cfg.model == "mistral-medium-latest"
    asyncio.run(go())
