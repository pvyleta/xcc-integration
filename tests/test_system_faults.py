"""Fault decoding and transition tests, without HA or a live controller."""
import importlib.util
from pathlib import Path
import pytest

spec = importlib.util.spec_from_file_location(
    "system_faults", Path(__file__).parents[1] / "custom_components/xcc/system_faults.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

DESCRIPTOR = '''<page><block data="DIAG1" name_en="Current errors">
<row text="Chyba" text_en="Flow error HP1" visData="1;A0B;1"><button prop="RESET"/></row>
<row text="Cidlo" text_en="Flow sensor HP1" visData="1;A0BOMER;1"/>
<row text_en="DHW heating element error" visData="1;CHYBY-TUVSANITERR;1"/>
</block><block data="DIAG1"><row text_en="History" visData="1;VARIANT;1"/></block></page>'''

def snapshot(packed=0, dhw=0):
    return f'''<PAGE><INPUT PS=";A0B;A0F;A0C;A0D;A0E;A0G;A0BOMER" VALUE="{packed}"/>
    <INPUT P="CHYBY-TUVSANITERR" VALUE="{dhw}"/></PAGE>'''

def test_labels_do_not_include_history_or_controls():
    labels = module.fault_definitions(DESCRIPTOR)
    assert set(labels) == {"A0B", "A0BOMER", "CHYBY-TUVSANITERR"}
    assert labels["A0B"] == "Flow error HP1"
    assert module.fault_definitions(DESCRIPTOR, False)["A0B"] == "Chyba"

@pytest.mark.parametrize("packed,flow,meter", [(0,False,False),(1,False,False),(2,True,False),(128,False,True),(130,True,True)])
def test_bit_positions_include_empty_slots(packed, flow, meter):
    result = module.fault_snapshot(snapshot(packed,1), module.fault_definitions(DESCRIPTOR))
    assert result == {"A0B":flow, "A0BOMER":meter, "CHYBY-TUVSANITERR":True}

@pytest.mark.parametrize("xml", ["Error: timeout", "<PAGE/>", "<LOGIN/>", snapshot(-1), snapshot(0,2), snapshot('bad')])
def test_bad_data_never_clears_fault(xml):
    tracker = module.FaultTracker()
    tracker.definitions = module.fault_definitions(DESCRIPTOR)
    tracker.update(snapshot(2))
    with pytest.raises(Exception):
        tracker.update(xml)
    assert not tracker.available
    assert tracker.active == {"A0B":"Flow error HP1"}
    assert tracker.update(snapshot(2)) == []

def test_transitions_initial_active_second_fault_and_clear():
    tracker = module.FaultTracker()
    tracker.definitions = module.fault_definitions(DESCRIPTOR)
    assert tracker.update(snapshot(2)) == [("A0B","Flow error HP1",True)]
    assert tracker.update(snapshot(2)) == []
    assert tracker.update(snapshot(130)) == [("A0BOMER","Flow sensor HP1",True)]
    assert tracker.update(snapshot(128)) == [("A0B","Flow error HP1",False)]
    assert tracker.update(snapshot(0)) == [("A0BOMER","Flow sensor HP1",False)]

def test_initial_clear_quiet_and_unknown_visibility_rejected():
    tracker = module.FaultTracker()
    tracker.definitions = module.fault_definitions(DESCRIPTOR)
    assert tracker.update(snapshot()) == []
    with pytest.raises(ValueError):
        module.fault_definitions(DESCRIPTOR.replace('1;A0B;1','2;A0B;1'))


# --- Real controller capture (no fault active at capture time) -------------

from tests.sample_io import read_sample_xml  # noqa: E402

SAMPLES = Path(__file__).parent / "sample_data"


def _real():
    return (read_sample_xml(SAMPLES / "diag.xml"), read_sample_xml(SAMPLES / "DIAG1.XML"))


def test_real_descriptor_yields_only_current_error_rows():
    descriptor, _ = _real()
    labels = module.fault_definitions(descriptor)
    assert len(labels) == 169
    assert labels["A0B"] == "Flow error HP1"
    assert labels["CHYBY-TUVSANITERR"] == "DHW heating element error"
    # Display variants live in the same packed bytes but are not error rows.
    assert not any(code.startswith("VARIANTAZOBRAZ") for code in labels)
    # The controller's English labels repeat; codes are the identity.
    assert len(set(labels.values())) < len(labels)
    assert len(set(module.fault_definitions(descriptor, False).values())) == len(labels)


def test_real_all_clear_snapshot_is_complete_and_quiet():
    descriptor, data = _real()
    tracker = module.FaultTracker()
    tracker.definitions = module.fault_definitions(descriptor)
    assert tracker.update(data) == []
    assert tracker.available and tracker.active == {}


def test_real_packed_byte_with_display_bit_set_is_not_a_fault():
    descriptor, data = _real()
    assert 'VARIANTAZOBRAZCERPADLA' in data
    snap = module.fault_snapshot(data, module.fault_definitions(descriptor))
    assert not any(snap.values())


def test_real_snapshot_decodes_a_raised_packed_bit():
    descriptor, data = _real()
    packed = 'PS=";A2B;A2F;A2C;A2D;A2E;A2G;A2BOMER" NAME="__R1976_USINT_u" VALUE="0"'
    assert packed in data
    tracker = module.FaultTracker()
    tracker.definitions = module.fault_definitions(descriptor)
    tracker.update(data)
    changes = tracker.update(data.replace(packed, packed.replace('VALUE="0"', 'VALUE="2"')))
    assert changes == [("A2B", "Flow error HP3", True)]
