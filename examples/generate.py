"""Generate standalone Loxone examples from synthetic values only."""

from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
from xml.etree import ElementTree as ET

BASE = Path(__file__).resolve().parent
HOST = "http://loxberry.invalid:8074"


def uid(key):
    h = uuid5(NAMESPACE_URL, "https://example.invalid/luxtronik/demo/" + key).hex
    return "-".join((h[:8], h[8:12], h[12:16], h[16:]))


def save(root, name):
    ET.indent(root)
    body = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    (BASE / name).write_bytes(b"\xef\xbb\xbf" + body + b"\n")


def demo():
    root = ET.Element("ControlList", Version="283", LxAV="88")
    doc = ET.SubElement(root, "C", Type="Document", V="17031112", U=uid("doc"),
                        Title="Luxtronik offline demo", ConfigVersion="17031112")
    ET.SubElement(doc, "C", Type="LoxLIVE", V="179", U=uid("demo"), Title="Offline")
    pg = ET.SubElement(doc, "C", Type="Program", V="179", U=uid("program"),
                       Title="Luxtronik", Ref=uid("demo"))
    page = ET.SubElement(pg, "C", Type="Page", V="179", U=uid("page"), Title="54 C handover")
    ET.SubElement(page, "IoData")

    def box(kind, label, x, y, w=2688, h=888, **props):
        return ET.SubElement(page, "C", Type=kind, V="179", U=uid(label), Title=label,
                             Px=str(x), Py=str(y), Px2=str(x+w), Py2=str(y+h), **props)

    def function(label, x, y, expression, inputs=()):
        block = box("Formula", label, x, y, h=1272, Nio="6", Formula=expression, Valid="true")
        for i, k in enumerate(("Input1", "Input2", "Input3", "Input4", "AQ", "TQ")):
            pin = ET.SubElement(block, "Co", K=k, U=uid(label+k))
            if i < len(inputs):
                pin.set("Nc", "1")
                ET.SubElement(pin, "In", Input=inputs[i])
        return uid(label+"AQ")

    box("Text", "Read first", 1728, 960, 15360, 1056,
        Text="OFFLINE DEMO   |   Simulate the handover only. No physical outputs.\n"
             "Change the example values in the four formulas on the left and simulate again.")
    inputs = [function(k, 2304, 2688+i*1632, v) for i, (k, v) in enumerate((
        ("Requested sequence", "42"), ("legionella_ready", "42"),
        ("Valid boiler temperature", "54.1"), ("Sensor or response error", "0")))]
    function("Permit only", 9408, 4608,
             "IF(I1>0;IF(I1==I2;IF(I3>=54;IF(I3<61;IF(I4==0;1;0);0);0);0);0)", inputs)
    box("Text", "Expected values", 8832, 6720, 8736, 1920,
        Text="Expected result   1\nAt 53.9 or 61 degrees   0\nDifferent sequence or sensor error   0\n"
             "This example does not latch a permit or control a heater.")
    save(root, "Luxtronik-demo.Loxone")


def templates():
    inp = ET.Element("VirtualHttpIn", Title="Luxtronik status", Address=HOST + "/loxone/status",
                     Poll="10", Timeout="1000", Allowedtimeouts="2")
    for field in ("phase", "busy", "manual_done", "manual_failed", "legionella_ready",
                  "legionella_failed", "retry_after"):
        ET.SubElement(inp, "VirtualHttpInCmd", Title="Luxtronik " + field,
                      Check='"' + field + r'":\v', Analog="true", Signed="false",
                      SourceValHigh="10000000", DestValHigh="10000000", MinVal="0", MaxVal="10000000")
    save(inp, "VI_Luxtronik.xml")
    out = ET.Element("VirtualOut", Title="Luxtronik", Address=HOST, CloseAfterSend="true")
    for mode in ("manual", "legionella"):
        path = "/loxone/" + mode
        header = "Authorization: Bearer <TOKEN>"
        ET.SubElement(out, "VirtualOutCmd", Title="Luxtronik " + mode, Analog="true",
                      CmdOn=path, CmdOff=path, CmdOnMethod="1", CmdOffMethod="1",
                      CmdOnHTTP=header, CmdOffHTTP=header, CmdOnPost='{"sequence":"<v.0>"}',
                      CmdOffPost='{"sequence":"0"}', SourceValHigh="10000000",
                      DestValHigh="10000000", Tx="false")
    save(out, "VO_Luxtronik.xml")


if __name__ == "__main__":
    demo()
    templates()
