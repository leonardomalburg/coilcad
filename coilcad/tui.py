"""Full-screen terminal app (Textual).

    python -m coilcad            (or: python -m coilcad app)

Tabs: Assistant (chat with Mistral), Design (direct edit form),
Target (inverse design form), Verify, History. The sidebar on the
Assistant tab always shows the current coil.
"""

import json
import shlex
import subprocess
import sys

from rich.console import Group
from rich.markdown import Markdown
from rich.panel import Panel
from rich.text import Text
from rich import box

from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import (Button, Checkbox, DataTable, Footer, Input, Label, RichLog,
                             Static, TabbedContent, TabPane)

from . import __version__, llm, render
from .assistant import DEFAULT_START, Session, run_turn
from .coil import Coil
from .design import direct_edit, inverse_design
from .inductance import estimate
from .units import to_mm, to_uh, UnitError
from .verify import verify

ACCENT = "#5fd7d7"

BANNER = [
    " ██████  ██████  ██ ██       ██████  █████  ██████ ",
    "██      ██    ██ ██ ██      ██      ██   ██ ██   ██",
    "██      ██    ██ ██ ██      ██      ███████ ██   ██",
    "██      ██    ██ ██ ██      ██      ██   ██ ██   ██",
    " ██████  ██████  ██ ███████  ██████ ██   ██ ██████ ",
]
GRADIENT = ["#5fd7ff", "#5fafff", "#8787ff", "#af87ff", "#d787d7", "#ff87af"]

HELP = """\
[b]Assistant tab[/b]  type a request in plain language, e.g.
  [cyan]reach 3 uH within 5 %, keep mean and wire diameter, max 25 mm overall[/]
  [cyan]what limits the inductance here?[/]

[b]Commands[/b]  (typed in the prompt, no LLM involved)
  /set turns=14 pitch=1.2mm     direct edit, applied after verification
  /target 3uH tol=5 extent=25mm vary=turns,pitch
  /verify   /undo   /reset   /history   /save \\[name]
  /show     3D view (separate window)    /png    save a picture
  /clear    clear the chat               /quit

[b]Keys[/b]
  Ctrl+E model and API key (also /settings, or /model <name>)
  Ctrl+G help         Ctrl+T next tab     Alt+1..5 go to tab (F1..F6 also work
  Ctrl+S save STEP    Ctrl+O 3D view      if your terminal passes F-keys through)
  Ctrl+Z undo         Ctrl+R verify       Ctrl+L clear chat     Ctrl+Q quit
  Tab / Shift+Tab move between fields; tabs can also be clicked.

[b]3D view[/b]  Ctrl+O opens a separate window that follows the current
design live: every applied change, undo or restore redraws it.

Units: lengths accept mm, cm, in, mil (default mm); inductance uH, nH, mH.
Every applied design is verified on the CAD solid and saved as STEP in the
session folder."""


# --------------------------------------------------------------------------
# small renderers
# --------------------------------------------------------------------------
def banner() -> Text:
    t = Text()
    for line in BANNER:
        for i, ch in enumerate(line):
            t.append(ch, style=GRADIENT[min(i * len(GRADIENT) // len(line), len(GRADIENT) - 1)])
        t.append("\n")
    t.append("air-core inductor CAD", style="bold")
    t.append("  ·  plain language in, verified solid out\n", style="italic dim")
    return t


def tips(online: bool) -> Text:
    t = Text("\nTips for getting started:\n", style="bold")
    lines = [
        ("1. ", "Describe a change: ", "set 14 turns with 0.8 mm wire"),
        ("2. ", "Or give a target: ", "3 uH within 5 %, max 25 mm overall"),
        ("3. ", "Ask when unsure: ", "why did the pitch go down?"),
        ("4. ", "", "/help for commands and keys"),
    ]
    for n, a, b in lines:
        t.append(n)
        t.append(a)
        t.append(b + "\n", style=ACCENT)
    if not online:
        t.append("\nNo API key yet: press Ctrl+E (or type /settings) to set the model and key.\n"
                 "Until then /commands and the tabs still work.\n", style="yellow")
    return t


def section_art(coil: Coil, width: int = 40) -> Text:
    """Axial cross-section of the winding, schematic.

    Top row: wire at angle 0; bottom row: the far side, half a pitch later.
    Turns are spaced evenly on the character grid, so it is to scale only
    roughly; the dimension line gives the real extent.
    """
    n, d_o = coil.turns, coil.outer_wire_dia
    extent = coil.axial_extent
    step = max(1, min(6, (width - 4) // max(n, 1)))   # columns per turn
    cols = step * n + 1
    rows = max(2, min(6, int(round(step * (coil.mean_dia + d_o) / coil.pitch / 2.2))))
    mark = "●" if step >= 2 else "█"

    def wire_row(shift):
        row = [" "] * (cols + 1)
        for k in range(n):
            row[k * step + shift] = mark
        return "".join(row)

    t = Text()
    t.append(" " + wire_row(0) + "\n", style="bold #d7af5f")
    for r in range(rows):
        t.append((" " + "·" * (cols + 1) + "  axis\n") if r == rows // 2 else "\n",
                 style="dim")
    t.append(" " + wire_row(step // 2) + "\n", style="bold #d7af5f")
    label = f" {extent:.2f} mm "
    inner = max(cols - 1, len(label))
    left = (inner - len(label)) // 2
    t.append(" ├" + "─" * left + label + "─" * (inner - left - len(label)) + "┤\n", style=ACCENT)
    t.append(f" OD {coil.mean_dia + d_o:.2f} mm · {n} turns · pitch {coil.pitch:g} mm",
             style="dim")
    return t


def side_view(coil: Coil, n: int, label: str) -> Group:
    ind = estimate(coil)
    title = f"Design #{n}" + (f"  ·  {label}" if label != "start" else "")
    big = Text.assemble((f"{ind['L_uH']:.3f}", f"bold {ACCENT}"), (" µH", "bold"),
                        ("  Wheeler\n", "dim"),
                        (f"{ind['L_ring_sum_uH']:.3f} µH ring sum  ({ind['wheeler_vs_ring_sum_pct']:+.1f} %)",
                         "dim"))
    return Group(
        Panel(big, title="[b]Inductance[/]", title_align="left", border_style=ACCENT, box=box.ROUNDED),
        Panel(render.coil_table(coil), title=f"[b]{title}[/]", title_align="left",
              border_style=ACCENT, box=box.ROUNDED),
        Panel(section_art(coil, 38), title="[b]Section[/]", title_align="left",
              border_style="#5f5f87", box=box.ROUNDED),
    )


def step_text(name: str, args: dict) -> Text:
    def q(v):
        return f"{v['value']:g} {v['unit']}" if isinstance(v, dict) and "value" in v else str(v)
    if name == "direct_edit":
        desc = ", ".join(f"{k}={q(v)}" for k, v in (args.get("changes") or {}).items())
        if args.get("max_extent"):
            desc += f", max {q(args['max_extent'])}"
    elif name == "inverse_design":
        desc = (f"target {q(args.get('target'))} ±{args.get('tol_pct')} %, vary "
                f"{','.join(args.get('vary', []))}"
                + (f", max {q(args['max_extent'])}" if args.get("max_extent") else ""))
    elif name == "apply_design":
        desc = " ".join(f"{k}={v}" for k, v in (args.get("coil") or {}).items() if k != "derived")
        if args.get("fixed"):
            desc += f"   fixed: {','.join(args['fixed'])}"
    else:
        desc = ""
    return Text.assemble(("  ▸ ", ACCENT), (name, "bold"), ("  " + desc, "dim"))


def result_text(name: str, res: dict) -> Text:
    def cs(c):
        return f"N={c['turns']}  D={c['mean_dia']:g}  d={c['wire_dia']:g}  p={c['pitch']:g} mm"
    if name == "get_design":
        return Text("    read current design", style="dim")
    if res.get("status") == "error":
        return Text("    error: " + ", ".join(e["code"] for e in res["errors"]), style="red")
    if name == "direct_edit":
        return Text(f"    {cs(res['coil'])}  →  {res['inductance']['L_uH']:.3f} µH")
    if res.get("status") == "ok":
        return Text(f"    found {cs(res['coil'])}  →  {res['inductance']['L_uH']:.3f} µH")
    if res.get("status") == "infeasible":
        n = res.get("nearest")
        return Text("    infeasible" + (f"; closest {n['inductance']['L_uH']:.3f} µH" if n else ""),
                    style="yellow")
    return Text("")


def verify_text(res: dict) -> Text:
    g = res.get("geometry") or {}
    if res["ok"]:
        t = Text.assemble(("  ✔ VERIFIED ", "bold green"),
                          ("solid valid · read-back · clearance · extent · constraints", "dim"))
    else:
        t = Text.assemble(("  ✘ REJECTED ", "bold red"),
                          (", ".join(e["code"] for e in res["errors"]), "red"))
    if g:
        t.append(f"\n    extent {g['axial_extent_mm']:.2f} mm · clearance "
                 f"{g['turn_clearance_mm']:.3f} mm · volume err {g['volume_rel_error']:+.0e}",
                 style="dim")
    return t


# --------------------------------------------------------------------------
# screens
# --------------------------------------------------------------------------
class HelpScreen(ModalScreen):
    BINDINGS = [Binding("escape,ctrl+g,f1,q", "app.pop_screen", "Close")]

    def compose(self) -> ComposeResult:
        with Vertical(id="helpbox"):
            yield Static(Text.from_markup(HELP))
            yield Static(Text("Esc to close", style="dim"), id="helphint")


class SettingsScreen(ModalScreen):
    """Model, API key and endpoint, changed while the app runs."""
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, cfg: llm.LLMConfig):
        super().__init__()
        self.cfg = cfg

    def compose(self) -> ComposeResult:
        with Vertical(id="setbox", classes="form"):
            yield Static(Text("Assistant settings", style="bold"))
            yield Static(Text("Applies immediately; the conversation is kept.", style="dim"))
            yield Label("Model")
            yield Input(self.cfg.model, id="s_model", placeholder="mistral-small-2603")
            yield Label("Mistral API key")
            yield Input(self.cfg.api_key, id="s_key", password=True, placeholder="paste key")
            yield Label("Endpoint")
            yield Input(self.cfg.base_url, id="s_url")
            yield Checkbox("Remember model and endpoint on this computer", True, id="s_save")
            yield Checkbox("Also remember the key (stored as plain text)", False, id="s_savekey")
            yield Static(Text(f"saved in {llm.CONFIG_PATH}", style="dim"))
            yield Static(id="s_status")
            with Horizontal(id="s_buttons"):
                yield Button("Test connection", id="s_test")
                yield Button("Apply", id="s_apply", variant="primary")
                yield Button("Cancel", id="s_cancel")

    def _cfg_from_form(self) -> llm.LLMConfig:
        return llm.LLMConfig(model=self.query_one("#s_model", Input).value.strip(),
                             api_key=self.query_one("#s_key", Input).value.strip(),
                             base_url=self.query_one("#s_url", Input).value.strip()
                             or llm.DEFAULT_BASE_URL,
                             temperature=self.cfg.temperature, seed=self.cfg.seed)

    @on(Button.Pressed, "#s_test")
    def _test(self) -> None:
        self.query_one("#s_status", Static).update(Text("checking...", style="dim"))
        self._run_check(self._cfg_from_form())

    @work(thread=True)
    def _run_check(self, cfg: llm.LLMConfig) -> None:
        ok, msg = llm.check_connection(cfg)
        self.app.call_from_thread(self.query_one("#s_status", Static).update,
                                  Text(("✔ " if ok else "✘ ") + msg, style="green" if ok else "red"))

    @on(Button.Pressed, "#s_apply")
    def _apply(self) -> None:
        cfg = self._cfg_from_form()
        if not cfg.model:
            self.query_one("#s_status", Static).update(Text("model is empty", style="red"))
            return
        if self.query_one("#s_save", Checkbox).value:
            llm.save_settings(cfg, include_key=self.query_one("#s_savekey", Checkbox).value)
        self.dismiss(cfg)

    @on(Button.Pressed, "#s_cancel")
    def action_cancel(self) -> None:
        self.dismiss(None)


class CoilApp(App):
    TITLE = "coilcad"
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    Screen { background: #161616; }
    #topbar { height: 3; border: round #5f5f87; padding: 0 1; }
    TabbedContent { height: 1fr; }
    #chatcol { width: 1fr; }
    #chat { height: 1fr; border: round #5f5f87; padding: 0 1; background: #161616; }
    #prompt { border: round #5fd7d7; background: #161616; }
    #prompt:disabled { border: round #5f5f87; }
    #side { width: 48; padding: 0 0 0 1; }
    #side_buttons { height: 1; margin-top: 1; }
    #side_buttons Button { width: 1fr; height: 1; border: none; min-width: 8; margin: 0 1 0 0; }
    .form { width: 42; border: round #5f5f87; padding: 0 1; height: 1fr; }
    .form Label { margin-top: 1; color: #8a8a8a; }
    .form Input { border: none; height: 1; padding: 0 1; background: #262626; }
    .form Input:focus { background: #303848; }
    .form Checkbox { border: none; padding: 0; margin-top: 1; background: #161616; }
    .form Button { width: 100%; margin-top: 1; height: 1; border: none; min-width: 10; }
    .out { width: 1fr; border: round #5f5f87; padding: 0 1; }
    #hist { height: 1fr; border: round #5f5f87; }
    #helpbox { width: 84; height: auto; border: round #5fd7d7; background: #1e1e1e;
               padding: 1 2; }
    HelpScreen, SettingsScreen { align: center middle; background: rgba(0, 0, 0, 0.55); }
    #setbox { width: 70; height: auto; border: round #5fd7d7; background: #1e1e1e; }
    #s_buttons { height: 1; margin-top: 1; }
    #s_buttons Button { width: 1fr; margin: 0 1 0 0; }
    #s_status { margin-top: 1; height: auto; }
    """
    # F-keys are often taken by the terminal itself (e.g. VS Code), so every
    # F-key also has a Ctrl or Alt alternative. priority=True: the app's keys
    # win over the text boxes' own ones (Input uses Ctrl+E for "end of line").
    BINDINGS = [
        Binding("ctrl+g,f1", "help", "Help", priority=True),
        Binding("ctrl+t", "next_tab", "Next tab", priority=True),
        Binding("ctrl+e", "settings", "Model/API", priority=True),
        Binding("alt+1,f2", "goto('tab-chat')", "Assistant", show=False, priority=True),
        Binding("alt+2,f3", "goto('tab-design')", "Design", show=False, priority=True),
        Binding("alt+3,f4", "goto('tab-target')", "Target", show=False, priority=True),
        Binding("alt+4,f5", "goto('tab-verify')", "Verify", show=False, priority=True),
        Binding("alt+5,f6", "goto('tab-history')", "History", show=False, priority=True),
        Binding("ctrl+s", "save", "Save STEP", priority=True),
        Binding("ctrl+o", "view3d", "3D view", priority=True),
        Binding("ctrl+z", "undo", "Undo", priority=True),
        Binding("ctrl+r", "verify", "Verify", priority=True),
        Binding("ctrl+l", "clear", "Clear chat", priority=True),
        Binding("ctrl+q", "quit", "Quit", priority=True),
    ]

    def __init__(self, start_path=None, model=None, offline=False):
        super().__init__()
        start = Coil.from_dict(json.loads(open(start_path or DEFAULT_START, encoding="utf-8").read()))
        # llm_cfg always exists so the settings screen can fill it in;
        # the session only gets it (chat on) once there is a key
        self.llm_cfg = llm.LLMConfig.from_env(model=model)
        usable = not offline and (self.llm_cfg.api_key or not self.llm_cfg.is_mistral)
        self.session = Session(start, self.llm_cfg if usable else None)
        self.last_target = None   # last inverse-design result on the Target tab
        self.viewer = None        # live 3D viewer process, if open

    # ---- layout -----------------------------------------------------------
    def compose(self) -> ComposeResult:
        yield Static(id="topbar")
        with TabbedContent(initial="tab-chat"):
            with TabPane("Assistant", id="tab-chat"):
                with Horizontal():
                    with Vertical(id="chatcol"):
                        yield RichLog(id="chat", wrap=True, markup=False, highlight=False)
                        yield Input(id="prompt")
                    with VerticalScroll(id="side"):
                        yield Static(id="side_view")
                        with Horizontal(id="side_buttons"):
                            yield Button("3D view  ^O", id="b_3d")
                            yield Button("Save STEP  ^S", id="b_save")
            with TabPane("Design", id="tab-design"):
                with Horizontal():
                    with VerticalScroll(classes="form"):
                        yield Static(Text("Direct edit", style="bold"))
                        yield Static(Text("Values accept units, e.g. 0.8mm, 31 mil.", style="dim"))
                        for fid, label in (("f_turns", "Turns"), ("f_mean", "Mean diameter"),
                                           ("f_wire", "Wire diameter"), ("f_pitch", "Pitch"),
                                           ("f_insul", "Insulated diameter (blank = bare)"),
                                           ("f_ext", "Max axial extent (optional)")):
                            yield Label(label)
                            yield Input(id=fid)
                        yield Button("Preview", id="b_preview")
                        yield Button("Apply (verify + save)", id="b_apply", variant="primary")
                        yield Button("Load current values", id="b_load")
                    yield VerticalScroll(Static(id="design_out"), classes="out")
            with TabPane("Target", id="tab-target"):
                with Horizontal():
                    with VerticalScroll(classes="form"):
                        yield Static(Text("Inverse design", style="bold"))
                        yield Static(Text("Diameters stay fixed; turns and/or pitch change.",
                                          style="dim"))
                        yield Label("Target inductance")
                        yield Input("3 uH", id="t_target")
                        yield Label("Tolerance (%)")
                        yield Input("5", id="t_tol")
                        yield Label("Max axial extent (optional)")
                        yield Input("25 mm", id="t_ext")
                        yield Checkbox("vary turns", True, id="t_turns")
                        yield Checkbox("vary pitch", True, id="t_pitch")
                        yield Button("Search", id="b_search")
                        yield Button("Apply result (verify + save)", id="b_tapply", variant="primary")
                    yield VerticalScroll(Static(id="target_out"), classes="out")
            with TabPane("Verify", id="tab-verify"):
                with Horizontal():
                    with VerticalScroll(classes="form"):
                        yield Static(Text("Verifier", style="bold"))
                        yield Static(Text("Builds the solid of the current design and checks it. "
                                          "Optional limits:", style="dim"))
                        yield Label("Max axial extent")
                        yield Input(id="v_ext")
                        yield Label("Target inductance")
                        yield Input(id="v_target")
                        yield Label("Tolerance (%)")
                        yield Input("5", id="v_tol")
                        yield Button("Run verifier", id="b_verify", variant="primary")
                    yield VerticalScroll(Static(id="verify_out"), classes="out")
            with TabPane("History", id="tab-history"):
                with Vertical():
                    yield DataTable(id="hist", cursor_type="row", zebra_stripes=True)
                    yield Button("Restore selected design", id="b_restore")
        yield Footer()

    def update_topbar(self) -> None:
        s = self.session
        model = (f"model [b]{s.cfg.model}[/b]" if s.cfg
                 else "[yellow]offline · Ctrl+E to set model and key[/yellow]")
        self.query_one("#topbar", Static).update(Text.from_markup(
            f"[b {ACCENT}]coilcad[/] [dim]{__version__}[/]   │   air-core inductor CAD   │   "
            f"{model}   │   [dim]session {s.dir.name}[/]"))
        self.query_one("#prompt", Input).placeholder = (
            "Describe a change or ask a question   (/help for commands)" if s.cfg
            else "Offline: /commands only, e.g. /set turns=14   (Ctrl+E: model and API key)")

    def on_mount(self) -> None:
        s = self.session
        chat = self.query_one("#chat", RichLog)
        chat.write(banner())
        chat.write(tips(s.cfg is not None))
        self.update_topbar()
        prompt = self.query_one("#prompt", Input)
        hist = self.query_one("#hist", DataTable)
        for col in ("#", "source", "N", "D mm", "d mm", "p mm", "extent mm", "L µH", "ring sum µH"):
            hist.add_column(col)
        self.refresh_design()
        self.action_load_form()
        prompt.focus()

    # ---- shared state updates --------------------------------------------
    def refresh_design(self) -> None:
        s = self.session
        label, coil = s.history[-1]
        if self.viewer_open():
            self._write_view_file()
        self.query_one("#side_view", Static).update(side_view(coil, len(s.history) - 1, label))
        hist = self.query_one("#hist", DataTable)
        hist.clear()
        for i, (lab, c) in enumerate(s.history):
            e = estimate(c)
            hist.add_row(str(i), lab, str(c.turns), f"{c.mean_dia:g}", f"{c.wire_dia:g}",
                         f"{c.pitch:g}", f"{c.axial_extent:.2f}", f"{e['L_uH']:.3f}",
                         f"{e['L_ring_sum_uH']:.3f}")

    def say(self, renderable) -> None:
        self.query_one("#chat", RichLog).write(renderable)

    def notify_design(self, before: Coil) -> None:
        self.refresh_design()
        self.action_load_form()
        self.say(Panel(render.coil_table(self.session.coil, before=before),
                       title=f"[b]Design #{len(self.session.history) - 1}[/]", title_align="left",
                       border_style=ACCENT, box=box.ROUNDED, expand=False))

    # ---- assistant ---------------------------------------------------------
    @on(Input.Submitted, "#prompt")
    def on_prompt(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        event.input.value = ""
        if not text:
            return
        self.say(Text.assemble(("\n› ", f"bold {ACCENT}"), (text, "bold")))
        if text.startswith("/"):
            self.slash(text)
        elif self.session.cfg is None:
            self.say(Text("  chat is off: press Ctrl+E (or /settings) to set the model and API key.",
                          style="yellow"))
        else:
            event.input.disabled = True
            event.input.placeholder = "thinking..."
            self.ask(text)

    @work(thread=True, exclusive=True, group="llm")
    def ask(self, text: str) -> None:
        def emit(kind, **data):
            self.call_from_thread(self.on_agent_event, kind, data)
        try:
            run_turn(self.session, text, emit)
        finally:
            self.call_from_thread(self._prompt_ready)

    def _prompt_ready(self) -> None:
        p = self.query_one("#prompt", Input)
        p.disabled = False
        self.update_topbar()
        p.focus()

    def on_agent_event(self, kind: str, d: dict) -> None:
        if kind == "step":
            self.say(step_text(d["name"], d["args"]))
        elif kind == "result":
            self.say(result_text(d["name"], d["result"]))
        elif kind == "verify":
            self.say(verify_text(d["result"]))
        elif kind == "design":
            self.notify_design(d["before"])
        elif kind == "text":
            self.say(Panel(Markdown(d["text"]), title="[b]coilcad[/]", title_align="left",
                           border_style="#8787ff", box=box.ROUNDED))
        elif kind == "error":
            self.say(Panel(Text(d["text"]), title="[b]error[/]", title_align="left",
                           border_style="red", box=box.ROUNDED))

    # ---- slash commands ------------------------------------------------------
    def slash(self, line: str) -> None:
        try:
            parts = shlex.split(line[1:])
        except ValueError as e:
            self.say(Text(f"  {e}", style="red"))
            return
        cmd, rest = (parts[0].lower(), parts[1:]) if parts else ("help", [])
        kv = {}
        for t in rest:
            k, _, v = t.partition("=")
            kv[k.strip().lower()] = v.strip()
        try:
            if cmd in ("quit", "exit", "q"):
                self.exit()
            elif cmd == "help":
                self.action_help()
            elif cmd == "settings":
                self.action_settings()
            elif cmd == "model":
                if not rest:
                    self.say(Text(f"  model: {self.llm_cfg.model}", style="dim"))
                else:
                    self.llm_cfg.model = rest[0]
                    self._settings_done(self.llm_cfg)
            elif cmd == "clear":
                self.action_clear()
            elif cmd == "set":
                ch = {k: (int(v) if k == "turns" else to_mm(v)) for k, v in kv.items()}
                res = direct_edit(self.session.coil, ch)
                if res["status"] != "ok":
                    self.say(Text("  not applied: " + ", ".join(e["code"] for e in res["errors"]),
                                  style="red"))
                else:
                    self.apply_in_background(Coil.from_dict(res["coil"]), line, {})
            elif cmd == "target":
                if not rest:
                    raise ValueError("usage: /target 3uH tol=5 extent=25mm vary=turns,pitch")
                target, tol = to_uh(rest[0]), float(kv.get("tol", 5))
                ext = to_mm(kv["extent"]) if kv.get("extent") else None
                res = inverse_design(self.session.coil, target, tol,
                                     kv.get("vary", "turns,pitch").split(","), max_extent=ext)
                if res["status"] == "ok":
                    self.say(result_text("inverse_design", res))
                    self.apply_in_background(Coil.from_dict(res["coil"]), line,
                                             {"fixed": ["mean_dia", "wire_dia", "insul_dia"],
                                              "max_extent": ext, "target_uH": target, "tol_pct": tol})
                else:
                    self.say(result_text("inverse_design", res))
            elif cmd == "verify":
                self.action_verify()
            elif cmd == "undo":
                self.action_undo()
            elif cmd == "reset":
                self.session.reset()
                self.refresh_design()
                self.say(Text("  back to the start design", style="dim"))
            elif cmd == "history":
                self.action_goto("tab-history")
            elif cmd == "save":
                self.action_save(rest[0] if rest else None)
            elif cmd == "show":
                self.action_view3d()
            elif cmd == "png":
                self.action_png()
            else:
                self.say(Text(f"  unknown command /{cmd}; /help lists them", style="yellow"))
        except (UnitError, ValueError, KeyError) as e:
            self.say(Text(f"  {e}", style="red"))

    @work(thread=True, group="cad")
    def apply_in_background(self, coil: Coil, label: str, request: dict, target_id: str = "") -> None:
        before = self.session.coil
        res = self.session.apply(coil, label, request)
        self.call_from_thread(self._after_apply, res, before, target_id)

    def _after_apply(self, res: dict, before: Coil, target_id: str) -> None:
        self.say(verify_text(res))
        if res["ok"]:
            self.notify_design(before)
        if target_id:
            out = self.query_one(target_id, Static)
            out.update(Group(render.status_line(res["ok"], "APPLIED", "REJECTED"),
                             render.verify_table(res)))
        self.notify("Design applied and saved" if res["ok"] else "Rejected by the verifier",
                    severity="information" if res["ok"] else "error")

    # ---- Design tab ----------------------------------------------------------
    def action_load_form(self) -> None:
        c = self.session.coil
        for fid, v in (("#f_turns", c.turns), ("#f_mean", c.mean_dia), ("#f_wire", c.wire_dia),
                       ("#f_pitch", c.pitch), ("#f_insul", c.insul_dia), ("#f_ext", None)):
            self.query_one(fid, Input).value = "" if v is None else f"{v:g}"

    def _form_changes(self) -> tuple[dict, float | None]:
        c = self.session.coil
        val = {fid: self.query_one(fid, Input).value.strip()
               for fid in ("#f_turns", "#f_mean", "#f_wire", "#f_pitch", "#f_insul", "#f_ext")}
        new = {"turns": int(val["#f_turns"]), "mean_dia": to_mm(val["#f_mean"]),
               "wire_dia": to_mm(val["#f_wire"]), "pitch": to_mm(val["#f_pitch"]),
               "insul_dia": to_mm(val["#f_insul"]) if val["#f_insul"] else None}
        changes = {k: v for k, v in new.items() if v != getattr(c, k)}
        ext = to_mm(val["#f_ext"]) if val["#f_ext"] else None
        return changes, ext

    @on(Button.Pressed, "#b_load")
    def _load(self) -> None:
        self.action_load_form()

    @on(Button.Pressed, "#b_preview")
    def _preview(self) -> None:
        out = self.query_one("#design_out", Static)
        try:
            changes, ext = self._form_changes()
        except (UnitError, ValueError) as e:
            out.update(Text(str(e), style="red"))
            return
        res = direct_edit(self.session.coil, changes, max_extent=ext)
        parts = [render.status_line(res["status"] == "ok", "PREVIEW", "PROBLEM"),
                 Text("changed: " + (", ".join(res.get("changed", [])) or "nothing"), style="dim")]
        if "coil" in res:
            parts += [render.panel(render.coil_table(res["coil"], before=self.session.coil), "Geometry"),
                      render.panel(render.inductance_table(res["inductance"]), "Inductance"),
                      render.panel(section_art(Coil.from_dict(res["coil"]), 56), "Section")]
        if res.get("errors"):
            parts.append(render.panel(render.errors_table(res["errors"]), "Problems", "red"))
        out.update(Group(*parts))

    @on(Button.Pressed, "#b_apply")
    def _apply(self) -> None:
        out = self.query_one("#design_out", Static)
        try:
            changes, ext = self._form_changes()
        except (UnitError, ValueError) as e:
            out.update(Text(str(e), style="red"))
            return
        res = direct_edit(self.session.coil, changes, max_extent=ext)
        if res["status"] != "ok":
            self._preview()
            return
        fixed = [k for k in ("turns", "mean_dia", "wire_dia", "pitch", "insul_dia") if k not in changes]
        out.update(Text("building and checking the solid...", style="dim"))
        self.apply_in_background(Coil.from_dict(res["coil"]), "design tab",
                                 {"fixed": fixed, "max_extent": ext}, "#design_out")

    # ---- Target tab ----------------------------------------------------------
    def _target_inputs(self):
        target = to_uh(self.query_one("#t_target", Input).value)
        tol = float(self.query_one("#t_tol", Input).value or 5)
        ext_s = self.query_one("#t_ext", Input).value.strip()
        ext = to_mm(ext_s) if ext_s else None
        vary = [v for v, cid in (("turns", "#t_turns"), ("pitch", "#t_pitch"))
                if self.query_one(cid, Checkbox).value]
        return target, tol, ext, vary

    @on(Button.Pressed, "#b_search")
    def _search(self) -> None:
        out = self.query_one("#target_out", Static)
        try:
            target, tol, ext, vary = self._target_inputs()
        except (UnitError, ValueError) as e:
            out.update(Text(str(e), style="red"))
            return
        res = inverse_design(self.session.coil, target, tol, vary, max_extent=ext)
        self.last_target = (res, target, tol, ext)
        if res["status"] == "error":
            out.update(render.panel(render.errors_table(res["errors"]), "Problems", "red"))
            return
        band = res["target_band_uH"]
        ok = res["status"] == "ok"
        c = res["coil"] if ok else res.get("nearest", {}).get("coil")
        ind = res["inductance"] if ok else res.get("nearest", {}).get("inductance")
        parts = [render.status_line(ok, "FOUND", "INFEASIBLE"),
                 Text(f"band {band[0]:.3f}–{band[1]:.3f} µH · vary {', '.join(vary)}"
                      f" · max extent {ext or '-'} mm", style="dim")]
        if not ok:
            parts.append(Text(res["proof"], style="yellow"))
        if c:
            parts += [render.panel(render.coil_table(c, before=self.session.coil),
                                   "Result" if ok else "Closest possible"),
                      render.panel(render.inductance_table(ind, band), "Inductance"),
                      render.panel(section_art(Coil.from_dict({k: v for k, v in c.items()
                                                               if k != "derived"}), 56), "Section")]
        if ok:
            parts.append(Text(f"{res['n_feasible_turn_counts']} feasible turn counts · "
                              f"{res['objective']}", style="dim"))
        out.update(Group(*parts))

    @on(Button.Pressed, "#b_tapply")
    def _tapply(self) -> None:
        if not self.last_target or self.last_target[0]["status"] != "ok":
            self.notify("Search first; only a found design can be applied", severity="warning")
            return
        res, target, tol, ext = self.last_target
        self.last_target = None   # the result belongs to the design it was searched from
        self.apply_in_background(Coil.from_dict({k: v for k, v in res["coil"].items() if k != "derived"}),
                                 "target tab",
                                 {"fixed": ["mean_dia", "wire_dia", "insul_dia"], "max_extent": ext,
                                  "target_uH": target, "tol_pct": tol}, "#target_out")

    # ---- Verify tab ------------------------------------------------------------
    @on(Button.Pressed, "#b_verify")
    def _verify_btn(self) -> None:
        self.action_verify()

    def action_verify(self) -> None:
        req = {}
        try:
            ext = self.query_one("#v_ext", Input).value.strip()
            tgt = self.query_one("#v_target", Input).value.strip()
            if ext:
                req["max_extent"] = to_mm(ext)
            if tgt:
                req.update(target_uH=to_uh(tgt),
                           tol_pct=float(self.query_one("#v_tol", Input).value or 5))
        except (UnitError, ValueError) as e:
            self.notify(str(e), severity="error")
            return
        self.query_one("#verify_out", Static).update(Text("building and checking the solid...",
                                                          style="dim"))
        self.run_verify(req)

    @work(thread=True, group="cad")
    def run_verify(self, req: dict) -> None:
        res = verify(self.session.coil, None, req)
        self.call_from_thread(self._show_verify, res)

    def _show_verify(self, res: dict) -> None:
        parts = [render.status_line(res["ok"], "VERIFIED", "REJECTED"),
                 render.panel(render.verify_table(res), "Checks", "green" if res["ok"] else "red")]
        if "inductance" in res:
            parts.append(render.panel(render.inductance_table(res["inductance"]),
                                      "Inductance (from read-back)"))
        if res.get("errors"):
            parts.append(render.panel(render.errors_table(res["errors"]), "Errors", "red"))
        if res.get("warnings"):
            parts.append(render.panel(render.errors_table(res["warnings"], "Warning", "yellow"),
                                      "Warnings", "yellow"))
        self.query_one("#verify_out", Static).update(Group(*parts))
        self.say(verify_text(res))

    # ---- History tab -----------------------------------------------------------
    @on(Button.Pressed, "#b_restore")
    def _restore(self) -> None:
        hist = self.query_one("#hist", DataTable)
        i = hist.cursor_row
        if i is None or i >= len(self.session.history) or i == len(self.session.history) - 1:
            return
        before = self.session.coil
        coil = self.session.history[i][1]
        self.session.history.append((f"restore #{i}", coil))
        self.notify_design(before)
        self.notify(f"Restored design #{i}")

    # ---- actions -----------------------------------------------------------------
    TAB_FOCUS = {"tab-chat": "#prompt", "tab-design": "#f_turns", "tab-target": "#t_target",
                 "tab-verify": "#b_verify", "tab-history": "#hist"}

    def action_goto(self, pane: str) -> None:
        # Focusing a widget inside a pane makes Textual show that pane; setting
        # .active alone loses, because focus then falls back into the old pane.
        self.query_one(TabbedContent).active = pane
        self.query_one(self.TAB_FOCUS[pane]).focus()

    def action_next_tab(self) -> None:
        order = list(self.TAB_FOCUS)
        cur = self.query_one(TabbedContent).active
        self.action_goto(order[(order.index(cur) + 1) % len(order)])

    def action_help(self) -> None:
        self.push_screen(HelpScreen())

    def action_settings(self) -> None:
        self.push_screen(SettingsScreen(self.llm_cfg), self._settings_done)

    def _settings_done(self, cfg) -> None:
        if cfg is None:
            return
        self.llm_cfg = cfg
        usable = bool(cfg.api_key) or not cfg.is_mistral
        self.session.cfg = cfg if usable else None
        self.update_topbar()
        if usable:
            self.say(Text(f"  assistant: {cfg.model} at {cfg.base_url}", style="dim"))
        else:
            self.say(Text("  no API key set: chat stays off", style="yellow"))

    def action_clear(self) -> None:
        self.query_one("#chat", RichLog).clear()

    def action_undo(self) -> None:
        before = self.session.coil
        if self.session.undo():
            self.notify_design(before)
            self.action_load_form()
        else:
            self.notify("Nothing to undo")

    def action_save(self, name: str | None = None) -> None:
        name = name or f"design_{len(self.session.history) - 1:02d}"
        files = self.session.save(name)
        self.notify(f"Saved {files['step']}")
        self.say(Text(f"  saved {files['step']}", style="dim"))

    # ---- 3D view ---------------------------------------------------------------
    def viewer_open(self) -> bool:
        return self.viewer is not None and self.viewer.poll() is None

    def _write_view_file(self):
        """Write the current design for the live viewer (atomic replace)."""
        self.session.dir.mkdir(parents=True, exist_ok=True)
        path = self.session.dir / "live_view.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.session.coil.to_dict()), encoding="utf-8")
        tmp.replace(path)
        return path

    def action_view3d(self) -> None:
        path = self._write_view_file()
        if self.viewer_open():
            self.notify("3D view is already open; it follows the design live")
            return
        # separate process, so the VTK window never blocks the app
        self.viewer = subprocess.Popen([sys.executable, "-m", "coilcad.viewer", str(path)],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.notify("Opening live 3D view in a separate window")

    @on(Button.Pressed, "#b_3d")
    def _b3d(self) -> None:
        self.action_view3d()

    @on(Button.Pressed, "#b_save")
    def _bsave(self) -> None:
        self.action_save()

    def action_png(self) -> None:
        png = self.session.dir / f"design_{len(self.session.history) - 1:02d}.png"
        subprocess.Popen([sys.executable, "-m", "coilcad", "estimate", "--coil",
                          str(self._write_view_file()), "--png", str(png)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.say(Text(f"  writing {png}", style="dim"))

    def on_unmount(self) -> None:
        if self.viewer_open():
            self.viewer.terminate()


def run_tui(start_path=None, model=None, offline=False) -> int:
    CoilApp(start_path, model, offline).run()
    return 0
