"""Local dashboard controls. No provider tokens or user-supplied endpoints."""
import logging
import sqlite3

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from . import inbox, model_panel, source_history, local_answers, search_samples

router = APIRouter()
models_report = model_panel.snapshot
inbox_report = inbox.snapshot
watch_report = source_history.snapshot


def _route(path, operation, hint):
    def call(body:dict):
        try:
            return JSONResponse(operation(body),headers={"Cache-Control":"private, no-store"})
        except (ValueError, TypeError, KeyError):
            raise HTTPException(400,hint) from None
        except (sqlite3.Error, OSError, RuntimeError):
            raise HTTPException(503,"Check local storage, service availability and permissions.") from None
    router.add_api_route(path,call,methods=["POST"],name=path.strip("/").replace("/","_"))


_route("/ai/search-samples",search_samples.save,"Check the source counts, day and question. A conflicting observation cannot replace an existing entry.")
_route("/model_panel/list",local_answers.models,"Start Ollama and check installed models.")
_route("/model_panel/configure",model_panel.configure,"Select up to four distinct installed model versions, languages and a valid time.")
_route("/model_panel/start",model_panel.start,"Save a model selection first and wait for active runs to finish.")
_route("/inbox/configure",inbox.configure,"Check local delivery settings.")
_route("/inbox/read",inbox.read,"Select a report in this workspace.")
_route("/portfolio_watch/search",source_history.search,"Check the page number and source filter.")
_route("/portfolio_watch/configure",source_history.configure,"Check local source history and access permissions.")


def tick():
    for task in (inbox.tick, model_panel.start, source_history.tick):
        try:
            task()
        except Exception as exc:
            logging.getLogger(__name__).warning("Local job %s interrupted (%s)",task.__module__,type(exc).__name__)
