"""Tkinter front end.

Tk is imported inside :func:`main` so this module can be imported headless.
"""

from __future__ import annotations

from demorgan_tool.pipeline import run
from demorgan_tool.render import render_scene, sample_path

_EXAMPLES = (
    "!(A&B | !C)",
    "(AB + C')'",
    "!(A && B || !C)",
    "(AB)'",
    "(A+B)'",
    "(A&B)|(A&!B)|(!A&B)",
)


def main(argv: list[str] | None = None) -> None:
    """Open the De Morgan reducer window."""
    try:
        import tkinter as tk
        from tkinter import filedialog, ttk
    except ImportError as exc:
        raise ImportError(
            "Tkinter is not available. Install python3-tk or use the command line."
        ) from exc

    root = tk.Tk()
    root.title("De Morgan reducer")
    root.geometry("980x720")

    state: dict[str, object] = {"result": None, "scene": None, "scale": 1.0}

    top = ttk.Frame(root, padding=8)
    top.pack(side=tk.TOP, fill=tk.X)

    ttk.Label(top, text="Equation").grid(row=0, column=0, sticky="w")
    equation = tk.StringVar(value="!(A&B | !C)")
    entry = ttk.Entry(top, textvariable=equation)
    entry.grid(row=1, column=0, columnspan=6, sticky="ew", pady=(2, 6))
    top.columnconfigure(0, weight=1)

    mode = tk.StringVar(value="single")
    style = tk.StringVar(value="ascii")
    minimize = tk.BooleanVar(value=False)

    ttk.Label(top, text="Mode").grid(row=2, column=0, sticky="w")
    ttk.OptionMenu(top, mode, "single", "single", "multi").grid(row=3, column=0, sticky="w")
    ttk.Label(top, text="Style").grid(row=2, column=1, sticky="w", padx=(12, 0))
    ttk.OptionMenu(top, style, "ascii", "ascii", "verilog", "overbar").grid(
        row=3, column=1, sticky="w", padx=(12, 0)
    )
    ttk.Checkbutton(top, text="Minimize", variable=minimize).grid(
        row=3, column=2, sticky="w", padx=(12, 0)
    )
    ttk.Button(top, text="Reduce", command=lambda: do_reduce()).grid(
        row=3, column=3, sticky="w", padx=(12, 0)
    )

    menubar = tk.Menu(root)
    examples = tk.Menu(menubar, tearoff=0)

    def load_example(text: str) -> None:
        equation.set(text)
        mode.set("single")
        do_reduce()

    for sample in _EXAMPLES:
        examples.add_command(label=sample, command=lambda s=sample: load_example(s))
    menubar.add_cascade(label="Examples", menu=examples)
    root.config(menu=menubar)

    notebook = ttk.Notebook(root)
    notebook.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=8, pady=4)

    steps_frame = ttk.Frame(notebook)
    verilog_frame = ttk.Frame(notebook)
    json_frame = ttk.Frame(notebook)
    circuit_frame = ttk.Frame(notebook)
    notebook.add(steps_frame, text="Steps")
    notebook.add(verilog_frame, text="Verilog")
    notebook.add(json_frame, text="JSON")
    notebook.add(circuit_frame, text="Circuit")

    steps_text = tk.Text(steps_frame, wrap="word", height=12)
    steps_text.pack(fill=tk.BOTH, expand=True)
    steps_text.tag_configure("err", foreground="#9b1c1c")
    verilog_text = tk.Text(verilog_frame, wrap="none")
    verilog_text.pack(fill=tk.BOTH, expand=True)
    json_text = tk.Text(json_frame, wrap="none")
    json_text.pack(fill=tk.BOTH, expand=True)

    zoom_bar = ttk.Frame(circuit_frame)
    zoom_bar.pack(side=tk.TOP, fill=tk.X)
    canvas_wrap = ttk.Frame(circuit_frame)
    canvas_wrap.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
    canvas = tk.Canvas(canvas_wrap, bg="#f3f0e8", highlightthickness=0)
    xscroll = ttk.Scrollbar(canvas_wrap, orient="horizontal", command=canvas.xview)
    yscroll = ttk.Scrollbar(canvas_wrap, orient="vertical", command=canvas.yview)
    canvas.configure(xscrollcommand=xscroll.set, yscrollcommand=yscroll.set)
    canvas.grid(row=0, column=0, sticky="nsew")
    yscroll.grid(row=0, column=1, sticky="ns")
    xscroll.grid(row=1, column=0, sticky="ew")
    canvas_wrap.rowconfigure(0, weight=1)
    canvas_wrap.columnconfigure(0, weight=1)

    def set_text(widget: tk.Text, text: str, error: bool = False) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", tk.END)
        if error:
            widget.insert("end", text, "err")
        else:
            widget.insert("end", text)
        widget.configure(state="disabled")

    def draw_scene() -> None:
        canvas.delete("all")
        scene = state.get("scene")
        if not scene:
            return
        scale = float(state["scale"])
        for item in scene["items"]:
            _draw_item(canvas, item, scale)
        width = int(scene["width"] * scale) + 8
        height = int(scene["height"] * scale) + 8
        canvas.configure(scrollregion=(0, 0, width, height))

    def zoom(factor: float) -> None:
        state["scale"] = max(0.4, min(3.0, float(state["scale"]) * factor))
        draw_scene()

    ttk.Button(zoom_bar, text="Zoom in", command=lambda: zoom(1.2)).pack(side=tk.LEFT, padx=4, pady=4)
    ttk.Button(zoom_bar, text="Zoom out", command=lambda: zoom(1 / 1.2)).pack(side=tk.LEFT, padx=4, pady=4)

    status = tk.Label(root, text="Ready", anchor="w", relief=tk.SUNKEN, padx=8, pady=4)
    status.pack(side=tk.BOTTOM, fill=tk.X)

    save_bar = ttk.Frame(root, padding=(8, 0, 8, 4))
    save_bar.pack(side=tk.BOTTOM, fill=tk.X)

    def current() -> dict | None:
        result = state.get("result")
        if not isinstance(result, dict) or not result.get("ok"):
            status.configure(text="Nothing to save yet", fg="#9b1c1c")
            return None
        return result

    def save_as(kind: str) -> None:
        result = current()
        if result is None:
            return
        specs = {
            "svg": ("SVG", ".svg", result["svg"]),
            "verilog": ("Verilog", ".v", result["verilog"]),
            "json": ("JSON", ".json", result["json"]),
            "dot": ("DOT", ".dot", result["dot"]),
        }
        title, ext, text = specs[kind]
        path = filedialog.asksaveasfilename(
            title=f"Save {title}",
            defaultextension=ext,
            filetypes=[(title, f"*{ext}"), ("All", "*.*")],
        )
        if not path:
            return
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        status.configure(text=f"Saved {path}", fg="#14532d")

    for kind, label in (
        ("svg", "Save SVG"),
        ("verilog", "Save Verilog"),
        ("json", "Save JSON"),
        ("dot", "Save DOT"),
    ):
        ttk.Button(save_bar, text=label, command=lambda k=kind: save_as(k)).pack(
            side=tk.LEFT, padx=(0, 6)
        )

    def do_reduce() -> None:
        result = run(
            equation.get(),
            mode=mode.get(),
            style=style.get(),
            minimize=bool(minimize.get()),
        )
        state["result"] = result
        if not result["ok"]:
            caret = result.get("caret") or result.get("error") or "parse error"
            set_text(steps_text, caret, error=True)
            set_text(verilog_text, "")
            set_text(json_text, "")
            state["scene"] = None
            canvas.delete("all")
            status.configure(text=result.get("error") or "Parse error", fg="#9b1c1c")
            return
        lines = [
            f"{step['number']}. {step['rule']}, {step['rule_name']}: {step['expression']}"
            for step in result["steps"]
        ]
        lines.append("")
        lines.append(f"NNF: {result['nnf']}")
        if result["minimized"] is not None or result["minimize_error"]:
            lines.append("")
            lines.append("Minimized (Quine-McCluskey):")
            lines.append(result["minimize_error"] or result["minimized"] or "")
        set_text(steps_text, "\n".join(lines))
        set_text(verilog_text, result["verilog"])
        set_text(json_text, result["json"])
        scene = render_scene(result["circuit"])
        state["scene"] = scene
        state["scale"] = 1.0
        draw_scene()
        ver = result["verification"]
        color = "#14532d" if ver["status"] == "pass" else "#9a3412"
        status.configure(text=f"Verification: {ver['status']}: {ver['message']}", fg=color)

    entry.bind("<Return>", lambda _event: do_reduce())
    root.mainloop()


def _draw_item(canvas, item: dict, scale: float) -> None:
    op = item["op"]
    if op == "rect":
        stroke = item.get("stroke") or ""
        outline = "" if stroke in ("", "none") else stroke
        canvas.create_rectangle(
            float(item["x"]) * scale,
            float(item["y"]) * scale,
            (float(item["x"]) + float(item["width"])) * scale,
            (float(item["y"]) + float(item["height"])) * scale,
            fill=item.get("fill") or "",
            outline=outline,
            width=max(1, float(item.get("stroke_width", 1.5)) * scale) if outline else 0,
        )
    elif op == "polyline":
        coords: list[float] = []
        for x, y in item["points"]:
            coords.extend((float(x) * scale, float(y) * scale))
        if len(coords) >= 4:
            canvas.create_line(
                *coords,
                fill=item.get("stroke") or "#1c1915",
                width=max(1, float(item.get("stroke_width", 1.5)) * scale),
                joinstyle="round",
                capstyle="round",
            )
    elif op == "circle":
        r = float(item["r"]) * scale
        cx = float(item["cx"]) * scale
        cy = float(item["cy"]) * scale
        canvas.create_oval(
            cx - r,
            cy - r,
            cx + r,
            cy + r,
            fill=item.get("fill") or "",
            outline=item.get("stroke") or "",
        )
    elif op == "text":
        anchor = {"start": "w", "middle": "center", "end": "e"}.get(
            str(item.get("anchor", "start")), "w"
        )
        size = max(1, int(round(float(item.get("size", 12)) * scale)))
        canvas.create_text(
            float(item["x"]) * scale,
            float(item["y"]) * scale,
            text=str(item.get("text", "")),
            fill=item.get("fill") or "#1c1915",
            font=("TkDefaultFont", size),
            anchor=anchor,
        )
    elif op == "path":
        pts = sample_path(str(item["d"]))
        coords = []
        for x, y in pts:
            coords.extend((x * scale, y * scale))
        if len(coords) >= 6:
            canvas.create_polygon(
                *coords,
                fill=item.get("fill") or "",
                outline=item.get("stroke") or "#1c1915",
                width=max(1, float(item.get("stroke_width", 1.5)) * scale),
                joinstyle="round",
            )
