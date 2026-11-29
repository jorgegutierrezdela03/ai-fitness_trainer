"""Render generation JSONL records as a readable HTML audit view."""

import html
import json
from pathlib import Path
from typing import Any


def _escape(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _format_value(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(str(item) for item in value) or "-"
    if isinstance(value, bool):
        return "Sí" if value else "No"
    if value is None:
        return "-"
    return str(value)


def _profile(profile: dict[str, Any]) -> str:
    limitations = profile.get("physical_limitations") or {}
    fields = [
        ("Usuario", profile.get("user_id")),
        ("Edad", f"{profile.get('age')} años" if profile.get("age") is not None else None),
        ("Sexo", profile.get("sex")),
        ("Altura", f"{profile.get('height_cm')} cm" if profile.get("height_cm") is not None else None),
        ("Peso", f"{profile.get('weight_kg')} kg" if profile.get("weight_kg") is not None else None),
        ("Experiencia", profile.get("experience_level")),
        ("Objetivos", profile.get("primary_goals")),
        ("Disponibilidad", (
            f"{profile.get('available_days_per_week')} días/semana"
            if profile.get("available_days_per_week") is not None else None
        )),
        ("Duración", (
            f"{profile.get('session_duration_minutes')} min"
            if profile.get("session_duration_minutes") is not None else None
        )),
        ("Estilo", profile.get("preferred_training_style")),
        ("Limitaciones", limitations.get("affected_areas") if limitations.get("has_limitations") else "No"),
    ]
    if limitations.get("description"):
        fields.append(("Descripción limitaciones", limitations["description"]))

    cells = "".join(
        f"<div class='fact'><dt>{_escape(label)}</dt><dd>{_escape(_format_value(value))}</dd></div>"
        for label, value in fields
    )
    return f"<dl class='profile-grid'>{cells}</dl>"


def _instructions(value: Any) -> str:
    if not isinstance(value, list):
        return _escape(value)
    return "<ul>" + "".join(f"<li>{_escape(item)}</li>" for item in value) + "</ul>"


def _exercise(exercise: dict[str, Any]) -> str:
    if not isinstance(exercise, dict):
        return ""

    badges = []
    for label, value in (
        ("Modalidad", exercise.get("modality")),
        ("Prioridad", exercise.get("priority")),
        ("Músculo", exercise.get("primary_muscle_group")),
    ):
        if value:
            badges.append(f"<span class='badge'><b>{_escape(label)}:</b> {_escape(value)}</span>")

    parameters = [
        ("Series", exercise.get("sets")),
        ("Repeticiones", exercise.get("reps")),
        ("Descanso", f"{exercise.get('rest_seconds')} s" if exercise.get("rest_seconds") is not None else None),
        ("RPE", exercise.get("rpe")),
        ("Duración", f"{exercise.get('duration_minutes')} min" if exercise.get("duration_minutes") is not None else None),
        ("Intensidad", exercise.get("cardio_intensity")),
    ]
    parameter_html = "".join(
        f"<div class='exercise-param'><b>{_escape(label)}</b><span>{_escape(_format_value(value))}</span></div>"
        for label, value in parameters
        if value not in (None, "", [])
    )

    return (
        "<article class='exercise'>"
        f"<h4>{_escape(exercise.get('name', 'Ejercicio sin nombre'))}</h4>"
        f"<div class='badges'>{''.join(badges)}</div>"
        f"<div class='exercise-params'>{parameter_html}</div>"
        f"<div class='instructions'><b>Instrucciones</b>{_instructions(exercise.get('instructions'))}</div>"
        "</article>"
    )


def _plan(plan: dict[str, Any]) -> str:
    if not isinstance(plan, dict):
        return "<div class='response-message'>La salida contiene un plan vacío o inválido.</div>"

    header = (
        "<div class='plan-header'>"
        f"<h3>{_escape(plan.get('title', 'Plan sin título'))}</h3>"
        "<div class='plan-meta'>"
        f"<span><b>Enfoque:</b> {_escape(_format_value(plan.get('main_focus')))}</span>"
        f"<span><b>Duración estimada:</b> {_escape(plan.get('estimated_duration_minutes'))} min</span>"
        "</div></div>"
    )

    warm_up = plan.get("warm_up")
    warm_html = ""
    if isinstance(warm_up, dict):
        warm_items = []
        for label, value in warm_up.items():
            if value:
                warm_items.append(
                    f"<div><b>{_escape(label.replace('_', ' ').title())}</b>"
                    f"{_instructions(value)}</div>"
                )
        warm_html = "<section class='plan-section'><h3>Calentamiento</h3>" + "".join(warm_items) + "</section>"

    main_items = plan.get("main_block")
    main_html = ""
    if isinstance(main_items, list):
        main_html = (
            "<section class='plan-section'><h3>Bloque principal</h3>"
            "<div class='exercise-list'>"
            + "".join(_exercise(item) for item in main_items)
            + "</div></section>"
        )

    cardio = plan.get("additional_cardio")
    cardio_html = ""
    if isinstance(cardio, dict):
        cardio_html = (
            "<section class='plan-section'><h3>Cardio adicional</h3>"
            f"<p><b>{_escape(cardio.get('activity_type'))}</b> — "
            f"{_escape(cardio.get('duration_minutes'))} min, "
            f"intensidad {_escape(cardio.get('intensity'))}</p>"
            f"{_instructions([cardio['instructions']] if cardio.get('instructions') else [])}"
            "</section>"
        )

    cool_down = plan.get("cool_down")
    cool_html = ""
    if isinstance(cool_down, dict):
        cool_html = (
            "<section class='plan-section'><h3>Vuelta a la calma</h3>"
            f"{_instructions(cool_down.get('exercises'))}"
            f"{'<p>' + _escape(cool_down['instructions']) + '</p>' if cool_down.get('instructions') else ''}"
            f"{'<p><b>Duración:</b> ' + _escape(cool_down['estimated_duration_minutes']) + ' min</p>' if cool_down.get('estimated_duration_minutes') else ''}"
            "</section>"
        )

    notes = ""
    if plan.get("general_notes"):
        notes = f"<section class='plan-section'><h3>Notas generales</h3><p>{_escape(plan['general_notes'])}</p></section>"

    return header + warm_html + main_html + cardio_html + cool_html + notes


def _raw_response(record: dict[str, Any]) -> str:
    raw_output = record.get("raw_output", "")
    try:
        response = json.loads(raw_output)
    except (json.JSONDecodeError, TypeError):
        return (
            "<div class='response-message invalid-response'><b>Salida no JSON</b>"
            f"<pre>{_escape(raw_output)}</pre></div>"
        )

    if not isinstance(response, dict):
        return f"<pre>{_escape(json.dumps(response, ensure_ascii=False, indent=2))}</pre>"

    response_type = response.get("response_type")
    if response_type == "plan":
        return _plan(response.get("plan"))
    if response_type == "clarification":
        items = "".join(f"<li>{_escape(item)}</li>" for item in response.get("questions", []))
        return f"<div class='response-message'><b>Clarificación solicitada</b><ul>{items}</ul></div>"
    if response_type in ("safety_referral", "out_of_scope"):
        title = "Derivación de seguridad" if response_type == "safety_referral" else "Fuera de alcance"
        reason = f"<p><b>Motivo:</b> {_escape(response.get('reason'))}</p>" if response.get("reason") else ""
        return (
            f"<div class='response-message'><b>{title}</b>{reason}"
            f"<p>{_escape(response.get('message'))}</p></div>"
        )
    return f"<pre>{_escape(json.dumps(response, ensure_ascii=False, indent=2))}</pre>"


def _record(record: dict[str, Any]) -> str:
    session_input = record.get("session_input") or {}
    profile = session_input.get("user_profile") or {}
    request = session_input.get("session_request", "")
    is_valid = bool(record.get("is_valid"))
    status = "válida" if is_valid else "no válida"
    status_class = "valid" if is_valid else "invalid"
    metadata = record.get("metadata") or {}
    latency = metadata.get("latency_seconds")
    latency_html = (
        f"<span><b>Latencia:</b> {_escape(round(float(latency), 2))} s</span>"
        if isinstance(latency, (int, float))
        else ""
    )

    errors = record.get("validation_errors") or []
    errors_html = ""
    if errors:
        items = "".join(
            f"<li><code>{_escape(error.get('location', ''))}</code>: "
            f"{_escape(error.get('message', ''))}</li>"
            for error in errors
            if isinstance(error, dict)
        )
        errors_html = f"<details class='validation-errors'><summary>Errores de validación ({len(errors)})</summary><ul>{items}</ul></details>"

    return (
        f"<article class='audit-card {status_class}' data-valid='{status_class}'>"
        "<header class='case-header'>"
        f"<div><span class='eyebrow'>Caso {_escape(record.get('case_id', 'Sin ID'))}</span>"
        f"<h2>{_escape(record.get('category', ''))}</h2></div>"
        f"<div class='status-row'><span class='status {status_class}'>{status}</span>{latency_html}</div>"
        "</header>"
        "<section class='user-section'>"
        "<h2>Usuario y petición</h2>"
        f"{_profile(profile)}"
        f"<div class='request'><b>Petición</b><p>{_escape(request)}</p></div>"
        "</section>"
        "<section class='plan-output'>"
        "<h2>Salida generada por el LLM</h2>"
        f"{errors_html}"
        f"{_raw_response(record)}"
        "</section>"
        "</article>"
    )


def render_generations(run_dir: Path) -> Path:
    run_dir = run_dir.resolve()
    source = run_dir / "generations.jsonl"
    if not source.exists():
        raise FileNotFoundError(f"Missing generations.jsonl in {run_dir}.")

    records = []
    with source.open(encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSONL at {source}:{line_number}: {error}") from error
            if not isinstance(record, dict):
                raise ValueError(f"Expected a JSON object at {source}:{line_number}.")
            records.append(record)

    valid_count = sum(1 for record in records if record.get("is_valid"))
    cards = "".join(_record(record) for record in records)
    run_config = run_dir / "run_config.json"
    run_name = run_dir.name
    if run_config.exists():
        try:
            config = json.loads(run_config.read_text(encoding="utf-8"))
            run_name = str(config.get("run_id") or run_name)
        except json.JSONDecodeError:
            pass

    output = f"""<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Auditoría — {_escape(run_name)}</title>
  <style>
    :root {{ color-scheme: light; --ink:#172033; --muted:#667085; --line:#dfe4ec; --blue:#3157d5; --blue-soft:#eef3ff; --green:#13795b; --green-soft:#e9f7f1; --red:#b42318; --red-soft:#fff0ed; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; background:#f4f6fa; color:var(--ink); font-family:Inter,Segoe UI,Arial,sans-serif; line-height:1.45; }}
    .toolbar {{ position:sticky; top:0; z-index:10; background:white; border-bottom:1px solid var(--line); padding:16px 24px; }}
    .toolbar-inner {{ max-width:1180px; margin:auto; display:flex; align-items:center; justify-content:space-between; gap:16px; }}
    .toolbar h1 {{ margin:0; font-size:20px; }}
    .filters {{ display:flex; gap:8px; }}
    .filter {{ border:1px solid var(--line); background:white; color:var(--ink); border-radius:999px; padding:7px 12px; cursor:pointer; }}
    .filter.active {{ background:var(--ink); color:white; border-color:var(--ink); }}
    main {{ max-width:1180px; margin:24px auto 64px; padding:0 24px; }}
    .summary {{ display:flex; gap:12px; margin-bottom:16px; }}
    .summary span {{ background:white; border:1px solid var(--line); border-radius:10px; padding:8px 12px; }}
    .audit-card {{ background:white; border:1px solid var(--line); border-radius:16px; box-shadow:0 8px 24px rgba(23,32,51,.06); margin-bottom:24px; overflow:hidden; }}
    .audit-card.hidden {{ display:none; }}
    .case-header {{ display:flex; justify-content:space-between; gap:16px; align-items:center; padding:18px 22px; border-bottom:1px solid var(--line); }}
    .eyebrow {{ color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.08em; }}
    .case-header h2 {{ margin:2px 0 0; font-size:22px; }}
    .status-row {{ display:flex; align-items:center; gap:10px; flex-wrap:wrap; justify-content:flex-end; }}
    .status {{ border-radius:999px; padding:5px 10px; font-weight:700; font-size:13px; }}
    .status.valid {{ background:var(--green-soft); color:var(--green); }}
    .status.invalid {{ background:var(--red-soft); color:var(--red); }}
    .user-section,.plan-output {{ padding:22px; }}
    .user-section {{ background:#fbfcff; border-bottom:1px solid var(--line); }}
    .user-section h2,.plan-output>h2 {{ margin:0 0 14px; font-size:18px; }}
    .profile-grid {{ display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:8px; margin:0 0 14px; }}
    .fact {{ background:white; border:1px solid var(--line); border-radius:9px; padding:9px 11px; }}
    .fact dt {{ color:var(--muted); font-size:12px; }}
    .fact dd {{ margin:2px 0 0; font-weight:700; }}
    .request {{ background:var(--blue-soft); border-left:4px solid var(--blue); border-radius:8px; padding:12px 14px; }}
    .request p {{ margin:5px 0 0; white-space:pre-wrap; }}
    .validation-errors {{ background:var(--red-soft); border:1px solid #f5bdb7; border-radius:8px; padding:10px 12px; margin-bottom:14px; }}
    .validation-errors ul {{ margin:8px 0 0; }}
    .plan-header {{ border-bottom:1px solid var(--line); margin-bottom:14px; padding-bottom:12px; }}
    .plan-header h3 {{ margin:0 0 6px; font-size:24px; }}
    .plan-meta {{ display:flex; gap:18px; color:var(--muted); }}
    .plan-section {{ margin-top:18px; }}
    .plan-section>h3 {{ margin:0 0 10px; font-size:17px; }}
    .exercise-list {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; }}
    .exercise {{ border:1px solid var(--line); border-radius:12px; padding:14px; }}
    .exercise h4 {{ margin:0 0 8px; font-size:16px; }}
    .badges {{ display:flex; flex-wrap:wrap; gap:5px; }}
    .badge {{ background:#f1f3f7; border-radius:999px; padding:4px 8px; font-size:12px; }}
    .exercise-params {{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:7px; margin:10px 0; }}
    .exercise-param {{ display:flex; flex-direction:column; background:#fafbfc; border-radius:7px; padding:7px; }}
    .exercise-param b {{ color:var(--muted); font-size:11px; }}
    .instructions ul,.plan-section ul {{ margin:5px 0 0; padding-left:20px; }}
    .response-message {{ background:#fafbfc; border:1px solid var(--line); border-radius:10px; padding:14px; }}
    pre {{ white-space:pre-wrap; overflow-wrap:anywhere; }}
    @media (max-width:800px) {{ .profile-grid,.exercise-list {{ grid-template-columns:1fr; }} .toolbar-inner {{ align-items:flex-start; flex-direction:column; }} .case-header {{ align-items:flex-start; }} }}
  </style>
</head>
<body>
  <nav class="toolbar">
    <div class="toolbar-inner">
      <h1>Auditoría de generaciones — {_escape(run_name)}</h1>
      <div class="filters" aria-label="Filtros">
        <button class="filter active" data-filter="all">Todos ({len(records)})</button>
        <button class="filter" data-filter="valid">Válidos ({valid_count})</button>
        <button class="filter" data-filter="invalid">No válidos ({len(records)-valid_count})</button>
      </div>
    </div>
  </nav>
  <main>
    <div class="summary"><span>{len(records)} casos</span><span>{valid_count} planes válidos</span></div>
    {cards}
  </main>
  <script>
    document.querySelectorAll('.filter').forEach(button => button.addEventListener('click', () => {{
      document.querySelectorAll('.filter').forEach(item => item.classList.remove('active'));
      button.classList.add('active');
      const filter = button.dataset.filter;
      document.querySelectorAll('.audit-card').forEach(card => {{
        card.classList.toggle('hidden', filter !== 'all' && card.dataset.valid !== filter);
      }});
    }}));
  </script>
</body>
</html>
"""
    destination = run_dir / "generations.html"
    destination.write_text(output, encoding="utf-8")
    return destination
