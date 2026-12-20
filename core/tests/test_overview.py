"""Exercise the free hosted route without real provider traffic."""

import asyncio
import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from plumb.pipeline import Analysis, analyse_repo
from plumb.server.config import server_settings, server_writer
from plumb.server.overview import FREE_ROUTER, LEGACY_MODEL
from plumb.server.worker import ServerWriter
from plumb.writer.models import ChatClient, ModelError
from tests.conftest import RepoBuilder
from tests.test_facts import sample_repo
from tests.test_report import FakeClient


@pytest.fixture
def analysis(make_repo: Callable[[str], RepoBuilder], tmp_path: Path) -> Analysis:
    return analyse_repo(str(sample_repo(make_repo).path), tmp_path / "w")


@pytest.fixture
def writer(tmp_path: Path) -> ServerWriter:
    env = {"PLUMB_MODEL": LEGACY_MODEL, "OPENROUTER_API_KEY": "mock"}
    assert server_settings(env).server_model == FREE_ROUTER
    result = server_writer(env, tmp_path / "cache")
    assert result and result.client.name == FREE_ROUTER
    return result


def test_one_verified_request_and_cache(
    monkeypatch: pytest.MonkeyPatch, analysis: Analysis, writer: ServerWriter
) -> None:
    fake = FakeClient()

    def answer(client: ChatClient, system: str, prompt: str, max_tokens: int) -> str:
        assert client.model == "openrouter/free" and client.json_mode
        assert client.retries == 0 and client.timeout <= 25
        return fake.complete(system, prompt, max_tokens)

    monkeypatch.setattr(ChatClient, "complete", answer)
    report = writer.write(analysis)
    assert report == writer.write(analysis)
    assert fake.calls == 1 and report.model == FREE_ROUTER
    assert len(report.sections[0].claims) == 1
    assert report.removed and "secret.py" in report.removed[0].text
    assert report.views and report.facts == analysis.facts.facts


def test_empty_answer_uses_only_free_fallback(
    monkeypatch: pytest.MonkeyPatch, analysis: Analysis, writer: ServerWriter
) -> None:
    calls: list[str] = []

    def answer(client: ChatClient, system: str, prompt: str, max_tokens: int) -> str:
        calls.append(client.model)
        if len(calls) == 1:
            return '{"claims":[]}'
        assert client.model == "openrouter/free" and not client.json_mode
        assert "one code observation" in system
        statement: str = json.loads(prompt)
        return statement.rstrip(".") + "."

    monkeypatch.setattr(ChatClient, "complete", answer)
    assert writer.write(analysis).model == FREE_ROUTER
    assert writer.write(analysis).model == FREE_ROUTER  # accepted retries are cached
    assert len(calls) == 2


@pytest.mark.parametrize(("status", "expected"), [(429, 1), (401, 1), (503, 2), (200, 2)])
def test_provider_errors_are_bounded(
    monkeypatch: pytest.MonkeyPatch,
    analysis: Analysis,
    writer: ServerWriter,
    status: int,
    expected: int,
    caplog: pytest.LogCaptureFixture,
) -> None:
    calls: list[str] = []

    async def post(client: httpx.AsyncClient, url: str, **kwargs: object) -> httpx.Response:
        calls.append(url)
        body = json.loads(json.dumps(kwargs["json"]))
        assert body["model"] == "openrouter/free" and "models" not in body
        assert body["reasoning"]["effort"] == "none"
        assert ("response_format" in body) == (len(calls) == 1)
        return httpx.Response(status, text="do-not-log-provider-details")

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    with pytest.raises(ModelError):
        writer.write(analysis)
    assert len(calls) == expected
    assert "do-not-log-provider-details" not in caplog.text


@pytest.mark.parametrize("addition", [" in made/up.py.", " with --invented-name."])
def test_retry_cannot_invent_a_source(
    addition: str,
    monkeypatch: pytest.MonkeyPatch,
    analysis: Analysis,
    writer: ServerWriter,
) -> None:
    def answer(client: ChatClient, system: str, prompt: str, max_tokens: int) -> str:
        if client.json_mode:
            return ""
        statement: str = json.loads(prompt)
        return statement + addition

    monkeypatch.setattr(ChatClient, "complete", answer)
    with pytest.raises(ModelError):
        writer.write(analysis)


def test_wall_deadline_cancels_an_open_response(monkeypatch: pytest.MonkeyPatch) -> None:
    cancelled: list[bool] = []

    async def wait(client: httpx.AsyncClient, url: str, **kwargs: object) -> httpx.Response:
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise
        raise AssertionError("request outlived the worker deadline")

    monkeypatch.setattr(httpx.AsyncClient, "post", wait)
    client = ChatClient(
        name=FREE_ROUTER, model="openrouter/free", key="mock", retries=0, timeout=0.1
    )
    with pytest.raises(ModelError, match="deadline"):
        client.complete("test", "test")
    assert cancelled
