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

import xml.etree.ElementTree as ET
from io import BufferedIOBase, RawIOBase, TextIOBase
from typing import Protocol, TypeGuard, cast

from ..utils import ensure_str

_FILE_MODE_CHARS = frozenset("rwxabt+u")
_MAX_WRAPPER_DEPTH = 4


class _TextWritable(Protocol):
    def write(self, data: str, /) -> object: ...
    def flush(self) -> object: ...


class _BinaryWritable(Protocol):
    def write(self, data: bytes, /) -> object: ...
    def flush(self) -> object: ...


def _file_mode_is_text(mode: str) -> bool | None:
    lower = mode.lower()
    if not lower or len(lower) > 3 or len(set(lower)) != len(lower):
        return None
    if not set(lower) <= _FILE_MODE_CHARS:
        return None
    if "u" in lower:
        return True if set(lower) <= {"r", "u"} else None
    base_modes = sum(ch in "rwxa" for ch in lower)
    if base_modes != 1 or ("b" in lower and "t" in lower):
        return None
    return "b" not in lower


def _is_text_stream(stream: object) -> TypeGuard[_TextWritable]:
    seen: list[object] = []
    current: object = stream
    for _ in range(_MAX_WRAPPER_DEPTH + 1):
        if current is None or any(prev is current for prev in seen):
            return False
        seen.append(current)
        if isinstance(current, TextIOBase):
            return True
        if isinstance(current, (RawIOBase, BufferedIOBase)):
            return False
        mode = getattr(current, "mode", None)
        if isinstance(mode, str):
            is_text = _file_mode_is_text(mode)
            if is_text is not None:
                return is_text
        current = getattr(current, "file", None)
    return False


class Event:
    """Represents an event or fragment of an event to be written by this modular input to Splunk.

    To write an input to a stream, call the ``write_to`` function, passing in a stream.
    """

    def __init__(
        self,
        data=None,
        stanza=None,
        time=None,
        host=None,
        index=None,
        source=None,
        sourcetype=None,
        done=True,
        unbroken=True,
    ):
        """There are no required parameters for constructing an Event

        **Example with minimal configuration**::

            my_event = Event(
                data="This is a test of my new event.",
                stanza="myStanzaName",
                time="%.3f" % 1372187084.000,
            )

        **Example with full configuration**::

            excellent_event = Event(
                data="This is a test of my excellent event.",
                stanza="excellenceOnly",
                time="%.3f" % 1372274622.493,
                host="localhost",
                index="main",
                source="Splunk",
                sourcetype="misc",
                done=True,
                unbroken=True,
            )

        :param data: ``string``, the event's text.
        :param stanza: ``string``, name of the input this event should be sent to.
        :param time: ``float``, time in seconds, including up to 3 decimal places to represent milliseconds.
        :param host: ``string``, the event's host, ex: localhost.
        :param index: ``string``, the index this event is specified to write to, or None if default index.
        :param source: ``string``, the source of this event, or None to have Splunk guess.
        :param sourcetype: ``string``, source type currently set on this event, or None to have Splunk guess.
        :param done: ``boolean``, is this a complete ``Event``? False if an ``Event`` fragment.
        :param unbroken: ``boolean``, Is this event completely encapsulated in this ``Event`` object?
        """
        self.data = data
        self.done = done
        self.host = host
        self.index = index
        self.source = source
        self.sourceType = sourcetype
        self.stanza = stanza
        self.time = time
        self.unbroken = unbroken

    def write_to(self, stream: _TextWritable | _BinaryWritable) -> None:
        """Write an XML representation of self, an ``Event`` object, to the given stream.

        The ``Event`` object will only be written if its data field is defined,
        otherwise a ``ValueError`` is raised.

        :param stream: stream to write XML to.
        """
        if self.data is None:
            raise ValueError("Events must have at least the data field set to be written to XML.")

        event = ET.Element("event")
        if self.stanza is not None:
            event.set("stanza", self.stanza)
        event.set("unbroken", str(int(self.unbroken)))

        # if a time isn't set, let Splunk guess by not creating a <time> element
        if self.time is not None:
            ET.SubElement(event, "time").text = str(self.time)

        # add all other subelements to this Event, represented by (tag, text)
        subelements = [
            ("source", self.source),
            ("sourcetype", self.sourceType),
            ("index", self.index),
            ("host", self.host),
            ("data", self.data),
        ]
        for node, value in subelements:
            if value is not None:
                ET.SubElement(event, node).text = value

        if self.done:
            ET.SubElement(event, "done")

        if _is_text_stream(stream):
            stream.write(ensure_str(ET.tostring(event)))
        else:
            cast(_BinaryWritable, stream).write(ET.tostring(event))
        stream.flush()
