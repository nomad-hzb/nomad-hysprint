"""PVcomB patterning steps in the experiment Excel: nano-imprint, anti-sticking and
hot embossing.

The two batch files were made with the Excel template (utils/excel_creator), so these
tests also check that the template's column names are the ones the parser reads.

- 20261208_pvcomb_mold_batch.xlsx: two glasses (M12, M13) of master T7. Resist spin
  coated, imprinted (M12 with Resist true, M13 false), then given an anti-sticking
  coating to be used as molds. Rigid cells go through the same nano-imprint step.
- 20261208_pvcomb_flexible_batch.xlsx: eight cells cut from two foils embossed with
  mold M12 (foil M12-6: cells 1-4, foil M12-7: cells 5-8).
- 20261217_pvcomb_excel_creator.xlsx: the example row of the Excel_creator Voila app
  (nomad-pv-analysis-apps), saved once so that the Nomad ID formula has a value.
"""

import datetime
import os

import pytest
from baseclasses.helper.solar_cell_batch_mapping import (
    get_duration,
    get_text_id,
    get_whole_number,
    map_nano_imprint,
)
from baseclasses.material_processes_misc import NanoImprint
from nomad.client import normalize_all, parse
from nomad.units import ureg

from utils import delete_json, set_monkey_patch


def parse_experiment(file, monkeypatch):
    set_monkey_patch(monkeypatch)
    file_archive = parse(os.path.join('tests', 'data', file))[0]
    entries = []
    for name in sorted(os.listdir(os.path.join('tests', 'data'))):
        if name.endswith('archive.json'):
            entry_archive = parse(os.path.join('tests', 'data', name))[0]
            normalize_all(entry_archive)
            entries.append(entry_archive.data)
    return file_archive, entries


def of_type(entries, type_name):
    return [e for e in entries if type(e).__name__ == type_name]


def lab_ids(entry):
    return sorted(s.lab_id for s in entry.samples)


@pytest.fixture
def mold_batch(monkeypatch):
    yield parse_experiment('20261208_pvcomb_mold_batch.xlsx', monkeypatch)
    delete_json()


@pytest.fixture
def flexible_batch(monkeypatch):
    yield parse_experiment('20261208_pvcomb_flexible_batch.xlsx', monkeypatch)
    delete_json()


@pytest.fixture
def excel_creator_file(monkeypatch):
    yield parse_experiment('20261217_pvcomb_excel_creator.xlsx', monkeypatch)
    delete_json()


def test_nano_imprint_one_entry_per_textured_glass(mold_batch):
    _, entries = mold_batch
    imprints = sorted(of_type(entries, 'HySprint_NanoImprint'), key=lambda e: e.textured_glass_id)

    # The glasses differ only in their textured glass ID, which keeps them apart.
    assert [e.textured_glass_id for e in imprints] == ['M12', 'M13']
    assert [lab_ids(e) for e in imprints] == [['HZB_pvcombmold_1_1_1'], ['HZB_pvcombmold_1_1_2']]

    # Glass M12 was imprinted into the resist itself, M13 was not
    assert [e.is_resist for e in imprints] == [True, False]

    ni = imprints[0]
    assert ni.texture_id == '7'  # a number typed in Excel is kept as text
    assert ni.positon_in_experimental_plan == 2
    assert ni.operator == 'Max Mustermann'
    assert ni.location == 'Nano-imprint setup'
    assert ni.uv_exposure.wavelength == 365 * ureg('nm')
    assert ni.uv_exposure.intensity == 20 * ureg('mW/cm**2')
    assert ni.uv_exposure.exposure_time == 90 * ureg('s')
    assert ni.uv_exposure.lamp_details == 'UV LED'
    assert ni.post_exposure_bake.temperature == ureg.Quantity(90, ureg('°C'))
    assert ni.post_exposure_bake.time == 270 * ureg('s')  # "4:30" is 4 min 30 s
    assert ni.post_exposure_bake.equipment == 'Hotplate'
    assert ni.hardbake.temperature == ureg.Quantity(150, ureg('°C'))
    assert ni.hardbake.time == 30 * ureg('minute')
    assert ni.hardbake.equipment == 'Oven'


def test_resist_is_the_spin_coating_material(mold_batch):
    _, entries = mold_batch
    (spin,) = of_type(entries, 'HySprint_SpinCoating')
    assert spin.layer[0].layer_material_name == 'mr-NIL210'
    assert lab_ids(spin) == ['HZB_pvcombmold_1_1_1', 'HZB_pvcombmold_1_1_2']


def test_anti_sticking_shared_by_both_molds(mold_batch):
    _, entries = mold_batch
    (treatment,) = of_type(entries, 'HySprint_AntiSticking')
    assert lab_ids(treatment) == ['HZB_pvcombmold_1_1_1', 'HZB_pvcombmold_1_1_2']
    assert treatment.positon_in_experimental_plan == 3
    assert treatment.material.name == 'trichloro(1H,1H,2H,2H-perfluorooctyl)silane'
    assert treatment.application_method == 'Vapour'
    assert treatment.temperature == ureg.Quantity(200, ureg('°C'))
    assert treatment.time == 60 * ureg('minute')
    assert treatment.location == 'Desiccator'


def test_hot_embossing_one_entry_per_foil(flexible_batch):
    file_archive, entries = flexible_batch
    embossings = sorted(of_type(entries, 'HySprint_HotEmbossing'), key=lambda e: e.foil_id)

    # Eight cells, two foils: the four cells of a foil share one entry.
    assert len(embossings) == 2
    assert [e.foil_id for e in embossings] == ['M12-6', 'M12-7']
    assert lab_ids(embossings[0]) == [f'HZB_pvcombflex_1_1_{n}' for n in range(1, 5)]
    assert lab_ids(embossings[1]) == [f'HZB_pvcombflex_1_1_{n}' for n in range(5, 9)]
    assert [e.mold_usage_count for e in embossings] == [6, 7]
    # batch + 8 cells + 1 substrate + 2 hot embossings
    assert len(file_archive.data.processed_archive) == 12


def test_hot_embossing_traces_cell_to_mold_and_texture(flexible_batch):
    _, entries = flexible_batch
    he = sorted(of_type(entries, 'HySprint_HotEmbossing'), key=lambda e: e.foil_id)[0]
    assert he.mold_id == 'M12'
    assert he.texture_id == '7'
    assert he.positon_in_experimental_plan == 1
    assert he.location == 'Hot press'

    s = he.settings
    assert s.stack_layers == 'press - mold - foil - planar glass - silicone - press'
    assert s.holding_temperature == ureg.Quantity(150, ureg('°C'))
    assert s.heating_time == 270 * ureg('s')  # "4:30" typed as text
    assert s.temperature_holding_time == 10 * ureg('minute')
    # A cell Excel shows as the time 10:00 means 10 min, not 10 h
    assert s.pressure_holding_time == 10 * ureg('minute')
    assert s.holding_oil_pressure == 2 * ureg('MPa')
    assert s.substrate_area == 25 * ureg('cm**2')
    assert s.piston_area == 50 * ureg('cm**2')
    assert s.demolding_temperature == ureg.Quantity(60, ureg('°C'))
    # Empty in the Excel; calculated from oil pressure x piston area / substrate area
    assert s.pressure_at_foil.to('MPa').magnitude == pytest.approx(4.0)


@pytest.mark.parametrize(
    'value, seconds',
    [
        (4.5, 270),  # a plain number is in minutes
        ('4:30', 270),  # minutes:seconds
        ('1:04:30', 3870),  # hours:minutes:seconds
        ('4 min 30 s', 270),
        ('4min30s', 270),
        ('45 s', 45),
        ('2 h', 7200),
        ('4,5', 270),
        (datetime.time(4, 30), 270),  # Excel turned "4:30" into a time of day
        (datetime.time(1, 4, 30), 3870),
    ],
)
def test_get_duration_reads_the_ways_times_are_written(value, seconds):
    assert get_duration({'t': value}, 't') == seconds * ureg('s')


def test_get_duration_empty_and_unreadable():
    assert get_duration({'t': float('nan')}, 't') is None
    assert get_duration({}, 't') is None
    assert get_duration({'t': 90}, 't', number_unit='s') == 90 * ureg('s')
    with pytest.raises(ValueError, match='duration'):
        get_duration({'t': 'soon'}, 't')


def test_ids_are_text():
    # A column with empty cells comes from Excel as floats: 7 arrives as 7.0
    assert get_text_id({'id': 7.0}, 'id') == '7'
    assert get_text_id({'id': ' M12 '}, 'id') == 'M12'
    assert get_text_id({'id': float('nan')}, 'id') is None


def test_resist_left_empty_is_not_false():
    _, archive = map_nano_imprint(1, 0, [], {'Resist': float('nan')}, 'upload', NanoImprint)
    assert archive.is_resist is None


def test_mold_usage_count_must_be_whole():
    assert get_whole_number({'n': 6.0}, 'n') == 6
    with pytest.raises(ValueError, match='whole number'):
        get_whole_number({'n': 3.5}, 'n')


def test_file_made_by_the_excel_creator_app(excel_creator_file):
    """Every column the app writes for the three steps arrives in its field."""
    _, entries = excel_creator_file
    (he,) = of_type(entries, 'HySprint_HotEmbossing')
    (ni,) = of_type(entries, 'HySprint_NanoImprint')
    (anti,) = of_type(entries, 'HySprint_AntiSticking')

    for position, step in enumerate((he, ni, anti), start=1):
        assert lab_ids(step) == ['HZB_FiNa_1_1_C-1']
        assert step.positon_in_experimental_plan == position
        assert step.operator == 'MaxMustermann'
        assert step.datetime.date() == datetime.date(2026, 1, 9)
    assert [s.location for s in (he, ni, anti)] == ['Hot press', 'Nano-imprint setup', 'Desiccator']

    assert (he.foil_id, he.mold_id, he.texture_id, he.mold_usage_count) == ('M12-6', 'M12', 'T7', 6)
    settings = he.settings
    assert settings.stack_layers == 'press - mold - foil - planar glass - silicone - press'
    assert settings.holding_temperature == ureg.Quantity(150, 'celsius')
    assert settings.heating_time == ureg.Quantity(4.5, 'minute')
    assert settings.temperature_holding_time == ureg.Quantity(10, 'minute')
    assert settings.holding_oil_pressure == ureg.Quantity(2, 'MPa')
    assert settings.pressure_holding_time == ureg.Quantity(10, 'minute')
    assert settings.substrate_area == ureg.Quantity(25, 'cm**2')
    assert settings.piston_area == ureg.Quantity(50, 'cm**2')
    assert settings.pressure_at_foil == ureg.Quantity(4, 'MPa')
    assert settings.demolding_temperature == ureg.Quantity(60, 'celsius')

    assert (ni.texture_id, ni.textured_glass_id, ni.is_resist) == ('T7', 'M12', True)
    assert ni.uv_exposure.lamp_details == 'UV LED'
    assert ni.uv_exposure.wavelength == ureg.Quantity(365, 'nm')
    assert ni.uv_exposure.intensity == ureg.Quantity(20, 'mW/cm**2')
    assert ni.uv_exposure.exposure_time == ureg.Quantity(90, 's')
    assert ni.post_exposure_bake.temperature == ureg.Quantity(90, 'celsius')
    assert ni.post_exposure_bake.time == ureg.Quantity(4.5, 'minute')
    assert ni.post_exposure_bake.equipment == 'Hotplate'
    assert ni.hardbake.temperature == ureg.Quantity(150, 'celsius')
    assert ni.hardbake.time == ureg.Quantity(30, 'minute')
    assert ni.hardbake.equipment == 'Oven'

    assert anti.material.name == 'trichloro(1H,1H,2H,2H-perfluorooctyl)silane'
    assert anti.application_method == 'Vapour'
    assert anti.temperature == ureg.Quantity(200, 'celsius')
    assert anti.time == ureg.Quantity(60, 'minute')
