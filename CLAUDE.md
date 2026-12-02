# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## State of the repo

Early scaffold for a HackSTEM hackathon project (AI Safety Innovation for Field Operations). Only `main.py` (a "Hello" stub) exists; `README.md` is empty and there are no dependencies, tests, linter or build config yet. Python 3.13 (`.python-version`, `pyproject.toml`), uv-style project layout.

- Run: `python main.py` (or `uv run main.py`)

The requirements live in `doc/HackSTEM_Proposal_Organized.docx.pdf` (the challenge brief) — read it before designing anything.

## What the project must build (from the brief)

An AI-powered, mobile-first **Field Safety Assistant** for wind-farm personnel that turns weather/lightning forecasts into role- and task-aware safety decisions, answering: *"Can I safely perform this task, at this place, at this time?"*

Pipeline: ingest forecast data (Omterra API) → assess risk by role/activity (threshold logic) → generate AI advice (recommendation + plain-language explanation) → deliver to user (app notification, or fallback such as cached data / simulated SMS).

Key domain constraints that shape the logic:
- Two roles: **Site Manager** (planning horizon up to 7 days) and **Site Technician** (24 h horizon).
- Six tasks, each needing a minimum run of *consecutive suitable hours* with different weather sensitivities: site access (whole working period), major corrective maintenance (5 h), crane operation (4 h, wind/gust sensitive), blade replacement (5 h, most wind-restrictive), blade delamination repair (3 h, wind + moisture + temperature), tower/nacelle inspection (2 h, least restrictive).
- Output per query: safety status, main hazards, **go / no-go / delay** recommendation, safest work window, short explanation (see brief §4.2).
- Thresholds, location, and assessment period are **confirmed on hackathon day** — keep them configurable rather than hard-coded.
- Optional extras: role/activity-aware alerts, what-if scenario simulator, offline/low-connectivity mode (maturity levels 1–4 in brief §7).
- Deliverables: prototype, user journey, technical approach, deployment/scalability concept.

## Weather API

Endpoint and variable identifiers are distributed only to registered participants at the event — never invent or commit them; use a placeholder/env var. Known request shape (brief §10.4): HTTP `POST` with JSON `{"from": <epoch ms>, "to": <epoch ms>, "coordinates": [{"lat": ..., "lon": ...}], "variables": []}`; empty `variables` returns all available variables. Response is JSON or CSV.
