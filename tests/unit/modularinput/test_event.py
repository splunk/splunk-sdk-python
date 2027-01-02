# Copyright © 2011-2026 Splunk, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License"): you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.


import re
import sys
from io import BytesIO, StringIO
from tempfile import NamedTemporaryFile, SpooledTemporaryFile
from typing import Protocol

import pytest

from splunklib.modularinput.event import ET, Event
from splunklib.modularinput.event_writer import EventWriter
from splunklib.modularinput.utils import xml_compare
from tests.unit.modularinput.modularinput_testlib import data_open


def test_event_without_enough_fields_fails(capsys):
    """Check that events without data throw an error"""
    with pytest.raises(ValueError), capsys.disabled():
        event = Event()
        event.write_to(sys.stdout)


def test_xml_of_event_with_minimal_configuration(capsys):
    """Generate XML from an event object with a small number of fields,
    and see if it matches what we expect."""

    event = Event(
        data="This is a test of the emergency broadcast system.",
        stanza="fubar",
        time="%.3f" % 1372187084.000,
    )

    event.write_to(sys.stdout)

    captured = capsys.readouterr()
    constructed = ET.fromstring(captured.out)
    with data_open("data/event_minimal.xml") as data:
        expected = ET.parse(data).getroot()

        assert xml_compare(expected, constructed)


def test_xml_of_event_with_more_configuration(capsys):
    """Generate XML from an even object with all fields set, see if
    it matches what we expect"""

    event = Event(
        data="This is a test of the emergency broadcast system.",
        stanza="fubar",
        time="%.3f" % 1372274622.493,
        host="localhost",
        index="main",
        source="hilda",
        sourcetype="misc",
        done=True,
        unbroken=True,
    )
    event.write_to(sys.stdout)

    captured = capsys.readouterr()

    constructed = ET.fromstring(captured.out)
    with data_open("data/event_maximal.xml") as data:
        expected = ET.parse(data).getroot()

        assert xml_compare(expected, constructed)


def test_writing_events_on_event_writer(capsys):
    """Write a pair of events with an EventWriter, and ensure that they
    are being encoded immediately and correctly onto the output stream"""

    ew = EventWriter(sys.stdout, sys.stderr)

    e = Event(
        data="This is a test of the emergency broadcast system.",
        stanza="fubar",
        time="%.3f" % 1372275124.466,
        host="localhost",
        index="main",
        source="hilda",
        sourcetype="misc",
        done=True,
        unbroken=True,
    )
    ew.write_event(e)

    captured = capsys.readouterr()

    first_out_part = captured.out

    with data_open("data/stream_with_one_event.xml") as data:
        found = ET.fromstring(f"{first_out_part}</stream>")
        expected = ET.parse(data).getroot()

        assert xml_compare(expected, found)
        assert captured.err == ""

    ew.write_event(e)
    ew.close()

    captured = capsys.readouterr()
    with data_open("data/stream_with_two_events.xml") as data:
        found = ET.fromstring(first_out_part + captured.out)
        expected = ET.parse(data).getroot()

        assert xml_compare(expected, found)


def test_error_in_event_writer():
    """An event which cannot write itself onto an output stream
    (such as because it doesn't have a data field set)
    should write an error. Check that it does so."""

    ew = EventWriter(sys.stdout, sys.stderr)
    e = Event()
    with pytest.raises(ValueError) as excinfo:
        ew.write_event(e)
    assert (
        str(excinfo.value) == "Events must have at least the data field set to be written to XML."
    )


def test_logging_errors_with_event_writer(capsys):
    """Check that the log method on EventWriter produces the
    expected error message."""

    ew = EventWriter(sys.stdout, sys.stderr)

    ew.log(EventWriter.ERROR, "Something happened!")

    captured = capsys.readouterr()
    assert captured.err == "ERROR Something happened!\n"


def test_write_xml_is_sane(capsys):
    """Check that EventWriter.write_xml_document writes sensible
    XML to the output stream."""

    ew = EventWriter(sys.stdout, sys.stderr)

    with data_open("data/event_maximal.xml") as data:
        expected_xml = ET.parse(data).getroot()

        ew.write_xml_document(expected_xml)
        captured = capsys.readouterr()
        found_xml = ET.fromstring(captured.out)

        assert xml_compare(expected_xml, found_xml)


def test_log_exception():
    out, err = StringIO(), StringIO()
    ew = EventWriter(out, err)

    exc = Exception("Something happened!")

    try:
        raise exc
    except Exception:
        ew.log_exception("ex1")

    assert out.getvalue() == ""

    # Remove paths and line
    err = re.sub(r'File "[^"]+', 'File "...', err.getvalue())
    err = re.sub(r"line \d+", "line 123", err)

    # One line
    assert err == (
        "ERROR ex1 - Traceback (most recent call last): "
        '  File "...", line 123, in test_log_exception '
        "    raise exc "
        "Exception: Something happened! "
    )


def _expected_event_stream_xml(event: Event) -> str:
    with StringIO() as expected_out:
        expected_writer = EventWriter(output=expected_out)
        expected_writer.write_event(event)
        expected_writer.close()
        return expected_out.getvalue()


def test_event_writer_with_named_temporary_file_text_mode() -> None:
    """EventWriter should serialize events to text-mode NamedTemporaryFile streams."""
    event = Event(data="0042 | قيمة & tax", time=0)
    expected_xml = _expected_event_stream_xml(event)

    with NamedTemporaryFile(mode="w+", encoding="utf-8") as temp_out:
        writer = EventWriter(output=temp_out)
        writer.write_event(event)
        writer.close()
        temp_out.seek(0)
        actual_xml = temp_out.read()

    assert actual_xml == expected_xml
    root = ET.fromstring(actual_xml)
    event_el = root.find("event")
    assert event_el is not None
    assert event_el.findtext("time") == "0"
    assert event_el.findtext("data") == "0042 | قيمة & tax"


def test_event_writer_with_spooled_temporary_file_text_mode() -> None:
    """EventWriter should serialize events to in-memory and rolled-over SpooledTemporaryFile."""
    event = Event(data="0042 | قيمة & tax", time=0)
    expected_xml = _expected_event_stream_xml(event)

    for max_size, expect_rolled in ((0, False), (1, True)):
        with SpooledTemporaryFile(max_size=max_size, mode="w+", encoding="utf-8") as temp_out:
            writer = EventWriter(output=temp_out)
            writer.write_event(event)
            writer.close()
            assert getattr(temp_out, "_rolled", False) is expect_rolled
            temp_out.seek(0)
            actual_xml = temp_out.read()
        assert actual_xml == expected_xml


def test_event_write_to_binary_streams() -> None:
    """Event.write_to should keep writing bytes to binary streams and wrappers."""
    event = Event(data="binary payload", time=0)

    with BytesIO() as buf:
        event.write_to(buf)
        parsed = ET.fromstring(buf.getvalue())
        assert parsed.findtext("data") == "binary payload"

    with NamedTemporaryFile(mode="w+b") as temp_bin:
        event.write_to(temp_bin)
        temp_bin.seek(0)
        parsed = ET.fromstring(temp_bin.read())
        assert parsed.findtext("data") == "binary payload"

    with SpooledTemporaryFile(mode="w+b") as spooled_bin:
        event.write_to(spooled_bin)
        spooled_bin.seek(0)
        parsed = ET.fromstring(spooled_bin.read())
        assert parsed.findtext("data") == "binary payload"


def test_event_write_to_custom_file_wrappers() -> None:
    """Event.write_to should inspect nested .file wrappers, .mode strings, and fallback safely."""
    event = Event(data="wrapped payload", time=1)

    class _TextStream(Protocol):
        def write(self, data: str, /) -> int: ...
        def flush(self) -> None: ...

    class TextFileWrapper:
        file: _TextStream

        def __init__(self, inner: _TextStream) -> None:
            self.file = inner

        def write(self, data: str) -> int:
            return self.file.write(data)

        def flush(self) -> None:
            self.file.flush()

    class BinaryFileWrapper:
        file: BytesIO

        def __init__(self, inner: BytesIO) -> None:
            self.file = inner

        def write(self, data: bytes) -> int:
            return self.file.write(data)

        def flush(self) -> None:
            self.file.flush()

    class ModeOnlyWrapper:
        mode: str
        chunks: list[str | bytes]

        def __init__(self, mode: str) -> None:
            self.mode = mode
            self.chunks = []

        def write(self, data: str | bytes) -> int:
            self.chunks.append(data)
            return len(data)

        def flush(self) -> None:
            pass

    class BareSink:
        chunks: list[str | bytes]

        def __init__(self) -> None:
            self.chunks = []

        def write(self, data: str | bytes) -> int:
            self.chunks.append(data)
            return len(data)

        def flush(self) -> None:
            pass

    class FlexibleWrapper:
        file: object
        chunks: list[str | bytes]

        def __init__(self, inner: object) -> None:
            self.file = inner
            self.chunks = []

        def write(self, data: str | bytes) -> int:
            self.chunks.append(data)
            return len(data)

        def flush(self) -> None:
            pass

    with StringIO() as text_inner:
        event.write_to(TextFileWrapper(text_inner))
        assert ET.fromstring(text_inner.getvalue()).findtext("data") == "wrapped payload"

    with NamedTemporaryFile(mode="w+", encoding="utf-8") as nested_temp:
        event.write_to(TextFileWrapper(nested_temp))
        nested_temp.seek(0)
        assert ET.fromstring(nested_temp.read()).findtext("data") == "wrapped payload"

    with BytesIO() as bin_inner:
        event.write_to(BinaryFileWrapper(bin_inner))
        assert ET.fromstring(bin_inner.getvalue()).findtext("data") == "wrapped payload"

    for text_mode in ("w+", "w+t", "W+", "rU"):
        mode_text = ModeOnlyWrapper(text_mode)
        event.write_to(mode_text)
        assert len(mode_text.chunks) == 1
        assert isinstance(mode_text.chunks[0], str)
        assert ET.fromstring(mode_text.chunks[0]).findtext("data") == "wrapped payload"

    for binary_or_unknown_mode in ("wb", "rb+", "WB", "raw", "strict", ""):
        mode_bin = ModeOnlyWrapper(binary_or_unknown_mode)
        event.write_to(mode_bin)
        assert len(mode_bin.chunks) == 1
        assert isinstance(mode_bin.chunks[0], bytes)
        assert ET.fromstring(mode_bin.chunks[0]).findtext("data") == "wrapped payload"

    bare_sink = BareSink()
    event.write_to(bare_sink)
    assert len(bare_sink.chunks) == 1
    assert isinstance(bare_sink.chunks[0], bytes)
    assert ET.fromstring(bare_sink.chunks[0]).findtext("data") == "wrapped payload"

    cyclic = FlexibleWrapper(None)
    cyclic.file = cyclic
    event.write_to(cyclic)
    assert len(cyclic.chunks) == 1
    assert isinstance(cyclic.chunks[0], bytes)

    with StringIO() as deep_inner:
        depth_4: FlexibleWrapper = FlexibleWrapper(
            FlexibleWrapper(FlexibleWrapper(FlexibleWrapper(deep_inner)))
        )
        event.write_to(depth_4)
        assert len(depth_4.chunks) == 1
        assert isinstance(depth_4.chunks[0], str)

        depth_5 = FlexibleWrapper(depth_4)
        event.write_to(depth_5)
        assert len(depth_5.chunks) == 1
        assert isinstance(depth_5.chunks[0], bytes)
