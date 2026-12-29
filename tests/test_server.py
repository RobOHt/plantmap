"""Talks to the server the way Claude does, through an MCP client."""

import asyncio
import json

import pytest
from mcp import Client

from plantmap.server import make_server
from plantmap.store import Store


@pytest.fixture
def plant(tmp_path):
    store = Store("lathe", tmp_path / "map.db")
    server = make_server("lathe", store)

    def call(name, **args):
        async def go():
            async with Client(server) as c:
                r = await c.call_tool(name, args)
                text = r.content[0].text
                return (not r.is_error, text)

        return asyncio.run(go())

    call.store = store
    call.server = server
    return call


PRESSURE = {"id": "oil_pressure", "name": "Oil pressure", "kind": "sensor", "tag": "Hyd_Pressure", "what": "Pressure of the hydraulic oil.",
            "proof": [{"kind": "file", "reads_as": "The signal list calls it the actual hydraulic pressure.", "file": "signal_list.csv", "quote": "hydraulic pressure analog ACTUAL value"}]}
ALARM = {"id": "pressure_alarm", "name": "Pressure alarm", "kind": "alarm", "tag": "Hyd_A_700202", "what": "Alarm for oil pressure out of range.",
         "proof": [{"kind": "file", "reads_as": "Named in the signal list.", "file": "signal_list.csv", "quote": "registered hydraulic pressure out of norm"}]}
LINK = {"source": "oil_pressure", "verb": "triggers", "target": "pressure_alarm", "claim": "Low oil pressure sets off the alarm.",
        "proof": [{"kind": "data", "reads_as": "The alarm came on while pressure was falling.", "sql": "SELECT time_s, value FROM stop_a WHERE node='Hyd_A_700202'"}]}


def approve_all(store):
    for t in store.rows("SELECT id FROM things"):
        store.decide("things", t["id"], "approved", "test", "")
    for k in store.rows("SELECT id FROM links"):
        store.decide("links", k["id"], "approved", "test", "")


def test_no_tool_can_approve(plant):
    async def names():
        async with Client(plant.server) as c:
            return [t.name for t in (await c.list_tools()).tools]

    tools = asyncio.run(names())
    assert "open_case" in tools and not [t for t in tools if any(w in t for w in ("approve", "decide", "review", "accept"))]


def test_plant_data_is_read_only(plant):
    for sql in ("DELETE FROM stop_a", "UPDATE stop_a SET value=1", "DROP TABLE stop_a", "ATTACH 'x.db' AS x", "PRAGMA writable_schema=1", "SELECT load_extension('x')", "CREATE TABLE x(a)"):
        ok, text = plant("query", why="try to change data", sql=sql)
        assert not ok, sql
    ok, text = plant("query", why="count", sql="SELECT COUNT(*) FROM stop_a")
    assert ok and json.loads(text)["rows"] == [[1195]]


def test_a_quote_that_is_not_in_the_file_is_refused(plant):
    fake = {**PRESSURE, "proof": [{"kind": "file", "reads_as": "Made up.", "file": "signal_list.csv", "quote": "pressure is given in bar"}]}
    ok, text = plant("suggest_things", things=[fake])
    assert json.loads(text)["added"] == [] and "isn't in signal_list.csv" in text


def test_unknown_signal_is_refused(plant):
    ok, text = plant("suggest_things", things=[{**PRESSURE, "tag": "Hyd_Pressure_2"}])
    assert "no signal called" in text


def test_nothing_is_published_before_the_review(plant):
    plant("suggest_things", things=[PRESSURE, ALARM])
    ok, text = plant("suggest_links", links=[LINK])
    assert json.loads(text)["added"][0]["id"] == 1
    ok, text = plant("add_chart", title="Pressure", recording="stop_a", tags=["Hyd_Pressure"])
    assert not ok and "still has to review" in text
    ok, text = plant("publish_insight", title="x", verdict="x", html="<p>x</p>", numbers=[])
    assert not ok and "still has to review" in text


def test_wrong_and_unchecked_numbers_are_refused(plant):
    plant("suggest_things", things=[PRESSURE, ALARM])
    plant("suggest_links", links=[LINK])
    approve_all(plant.store)
    ok, text = plant("add_chart", title="Pressure in stop A", recording="stop_a", tags=["Hyd_Pressure", "Hyd_A_700202"], start="160", end="245")
    assert ok and json.loads(text)["it_shows"][0]["lowest"] == 278
    low = {"says": "278", "means": "lowest pressure", "sql": "SELECT MIN(CAST(value AS REAL)) FROM stop_a WHERE node='Hyd_Pressure'"}
    page = "<p>Pressure fell to 278 in stop A.</p>{{chart:1}}"
    ok, text = plant("publish_insight", title="Oil is leaking", verdict="Leak", html=page.replace("278", "300"), numbers=[{**low, "says": "300"}], names=["stop A"])
    assert not ok and "the data says 278" in text
    ok, text = plant("publish_insight", title="Oil is leaking", verdict="Leak", html=page + "<p>It took 21 s.</p>", numbers=[low], names=["stop A"])
    assert not ok and "no query for these numbers in your text: 21" in text
    ok, text = plant("publish_insight", title="Oil is leaking", verdict="Leak", html=page + "<script>x</script>", numbers=[low], names=["stop A"])
    assert not ok and "<script>" in text
    ok, text = plant("publish_insight", title="Oil is leaking", verdict="Leak", html=page, numbers=[low], names=["stop A"])
    assert ok, text


def test_every_verb_is_explained():
    from typing import get_args

    from plantmap.server import VERB_HELP, VERBS

    assert all(f"\n{v}: " in VERB_HELP for v in get_args(VERBS))


def test_run_log_keeps_failures(plant):
    plant("query", why="look at a table that isn't there", sql="SELECT * FROM nowhere")
    row = plant.store.rows("SELECT * FROM calls")[-1]
    assert row["tool"] == "query" and row["ok"] == 0 and "nowhere" in row["note"]
