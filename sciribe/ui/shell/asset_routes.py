"""The Word view's images (Phase 5 step 1): a file inserted, pasted or dropped is sent
here and kept in the window's paper; the editor shows it from here."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from sciribe.core.document.chart_import import MAX_BYTES as IMPORT_MAX_BYTES
from sciribe.core.document.chart_import import ImportRefused, read_table
from sciribe.core.document.charts import Chart, draw
from sciribe.core.document.gantt import reading
from sciribe.core.document.images import MAX_BYTES, ImageRefused, image_note
from sciribe.core.text import tx

if TYPE_CHECKING:
    from sciribe.ui.shell.windows import Windows


def install(app: FastAPI, windows: Windows) -> None:
    @app.get("/asset/{wid}/{asset_id}/{name}")
    def asset_file(wid: str, asset_id: str, name: str) -> Response:
        """An image kept in the paper, as the Word view shows it."""
        session = windows.sessions.get(wid)
        asset = session.docs.document.assets.get(asset_id) if session else None
        if asset is None or asset.name != name:
            raise HTTPException(404)
        # An asset never changes under its id.
        headers = {"Cache-Control": "private, max-age=31536000, immutable"}
        return Response(asset.data, media_type=asset.mime or None, headers=headers)

    @app.get("/assets/{wid}")
    def asset_list(wid: str) -> JSONResponse:
        """The files kept in the paper, for the Assets tab (step 5b); the tab tells which
        are shown by a figure."""
        session = windows.sessions.get(wid)
        if session is None:
            raise HTTPException(404)
        assets = session.docs.document.assets.values()
        items = [
            {
                "ref": a.ref,
                "id": a.id,
                "name": a.name,
                "size": len(a.data),
                "key": a.key,
                "chart": a.chart is not None,
            }
            for a in assets
        ]
        return JSONResponse({"assets": items})

    @app.delete("/asset/{wid}/{asset_id}")
    def asset_delete(wid: str, asset_id: str) -> JSONResponse:
        """A file deleted for good from the Assets tab (step 5b)."""
        session = windows.sessions.get(wid)
        if session is None:
            raise HTTPException(404)
        return JSONResponse({"ok": session.docs.delete_asset(asset_id)})

    @app.get("/chart/{wid}/{asset_id}")
    def chart_data(wid: str, asset_id: str) -> JSONResponse:
        """A chart's data and settings, for the dialog to edit it again (step 6b-1)."""
        session = windows.sessions.get(wid)
        asset = session.docs.document.assets.get(asset_id) if session else None
        if asset is None or asset.chart is None:
            raise HTTPException(404)
        return JSONResponse({"chart": asset.chart})

    @app.post("/chart/{wid}/preview")
    async def chart_preview(wid: str, request: Request) -> JSONResponse:
        """The chart dialog's preview (Phase 5 step 6): the chart drawn as SVG, and the
        cells drawn that aren't clean numbers, for the dialog to mark."""
        session = windows.sessions.get(wid)
        if session is None:
            raise HTTPException(404)
        chart = Chart.from_json(await request.json())
        style = session.docs.chart_style(chart)
        svg = await asyncio.to_thread(draw, chart, style, "svg")
        language = session.docs.document.language or "en-US"
        reply = {
            "svg": svg.decode(),
            "notes": chart.notes(language),
            "drawable": chart.drawable(language),
            "two_columns": session.docs.template.columns > 1,
        }
        if chart.kind == "gantt":
            reply["reading"] = reading(chart, language).to_json()
        return JSONResponse(reply)

    @app.post("/chart/{wid}/import")
    async def chart_import(
        wid: str,
        request: Request,
        name: str = "",
        sep: str = "",
        decimal: str = "",
        header: str = "",
        sheet: str = "",
    ) -> JSONResponse:
        """A CSV or Excel file read for the chart dialog (step 6a-2): the table, what was
        chosen, and a question when something isn't clear; or why it can't be read.
        Choices made in the dialog come back as parameters. Nothing is kept."""
        if windows.sessions.get(wid) is None:
            raise HTTPException(404)
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > IMPORT_MAX_BYTES:
                return JSONResponse(
                    {
                        "error": tx(
                            "assets.the_file_is_larger_than",
                            import_max_bytes=IMPORT_MAX_BYTES >> 20,
                        )
                    }
                )
        choice = {"true": True, "false": False}.get(header)
        try:
            table = await asyncio.to_thread(
                read_table,
                bytes(data),
                name,
                sep=sep or None,
                decimal=decimal or None,
                header=choice,
                sheet=sheet or None,
            )
        except ImportRefused as exc:
            return JSONResponse({"error": str(exc)})
        return JSONResponse(table.to_json())

    @app.post("/chart/{wid}")
    async def chart_insert(wid: str, request: Request) -> JSONResponse:
        """The chart inserted (step 6): kept in the paper as its drawing, a PDF, with
        its data and settings; or the reason it can't be, worded for the user."""
        session = windows.sessions.get(wid)
        if session is None:
            raise HTTPException(404)
        chart = Chart.from_json(await request.json())
        language = session.docs.document.language or "en-US"
        if chart.kind == "gantt":
            if chart.start < 0 and chart.end < 0:
                return JSONResponse({"error": tx("assets.choose_the_start_and_end")})
            if not chart.drawable(language):
                return JSONResponse({"error": tx("assets.no_task_has_a_start")})
        elif not chart.series:
            return JSONResponse({"error": tx("assets.choose_at_least_one_column")})
        elif not chart.drawable():
            return JSONResponse({"error": tx("assets.the_columns_drawn_have_no")})
        style = session.docs.chart_style(chart)
        pdf = await asyncio.to_thread(draw, chart, style, "pdf")
        asset = session.docs.add_chart(chart, pdf, style)
        wide = chart.kind == "gantt" and chart.wide and session.docs.template.columns > 1
        return JSONResponse({"asset": asset.ref, "wide": wide})

    @app.post("/asset/{wid}")
    async def asset_upload(wid: str, request: Request, name: str = "") -> JSONResponse:
        """A file inserted, pasted or dropped in the Word view: kept in the paper, or
        the reason it can't be, worded for the user."""
        session = windows.sessions.get(wid)
        if session is None:
            raise HTTPException(404)
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > MAX_BYTES:
                return JSONResponse(
                    {"error": tx("assets.the_image_is_larger_than", max_bytes=MAX_BYTES >> 20)}
                )
        try:
            asset = session.docs.add_image(bytes(data), name)
        except ImageRefused as exc:
            return JSONResponse({"error": str(exc)})
        return JSONResponse({"asset": asset.ref, "note": image_note(asset)})
