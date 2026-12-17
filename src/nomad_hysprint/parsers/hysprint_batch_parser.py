#!/usr/bin/env python3
"""
Created on Fri Sep 27 09:08:03 2024

@author: a2853
"""

#
# Copyright The NOMAD Authors.
#
# This file is part of NOMAD. See https://nomad-lab.eu for further info.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#

import pandas as pd
from baseclasses.helper.solar_cell_batch_mapping import (
    get_reference,
    map_annealing_class,
    map_anti_sticking,
    map_atomic_layer_deposition,
    map_basic_sample,
    map_batch,
    map_blade_coating,
    map_cleaning,
    map_evaporation,
    map_generic,
    map_hot_embossing,
    map_inkjet_printing,
    map_laser_scribing,
    map_nano_imprint,
    map_screen_printing,
    map_sdc,
    map_spin_coating,
    map_sputtering,
    map_substrate,
)
from baseclasses.helper.utilities import convert_datetime, create_archive
from nomad.datamodel import EntryArchive
from nomad.datamodel.data import EntryData
from nomad.datamodel.metainfo.basesections import Entity
from nomad.metainfo import Quantity
from nomad.parsing import MatchingParser

from nomad_hysprint.parsers.file_parser.ink_recycling_mappers import map_ink_recycling
from nomad_hysprint.schema_packages.hysprint_package import (
    HySprint_Annealing,
    HySprint_AntiSticking,
    HySprint_Batch,
    HySprint_BladeCoating,
    HySprint_Cleaning,
    HySprint_Evaporation,
    HySprint_HotEmbossing,
    HySprint_Inkjet_Printing,
    HySprint_LaserScribing,
    HySprint_NanoImprint,
    HySprint_Process,
    HySprint_Sample,
    HySprint_ScreenPrinting,
    HySprint_SlotDieCoating,
    HySprint_SpinCoating,
    HySprint_Sputtering,
    HySprint_Substrate,
    IRIS_AtomicLayerDeposition,
    ProcessParameter,
)
from nomad_hysprint.schema_packages.ink_recycling_package import (
    InkRecycling_RecyclingExperiment,  # Added back this import
)

"""
This is a hello world style example for an example parser/converter.
"""


# Internal column of the process snapshot parser (the process id of a step); not a parameter.
RECIPE_COLUMN = 'Snapshot process'


class RawHySprintExperiment(EntryData):
    processed_archive = Quantity(type=Entity, shape=['*'])


def map_patterning_step(col, i, j, lab_ids, row, upload_id):  # noqa: PLR0913, PLR0917
    """Nano-imprint, anti-sticking or hot embossing (PVcomB patterning), if `col` is one."""
    name = col.lower()
    if 'nano' in name and 'imprint' in name:
        return [map_nano_imprint(i, j, lab_ids, row, upload_id, HySprint_NanoImprint)]
    if 'anti' in name and 'sticking' in name:
        return [map_anti_sticking(i, j, lab_ids, row, upload_id, HySprint_AntiSticking)]
    if 'hot' in name and 'embossing' in name:
        return [map_hot_embossing(i, j, lab_ids, row, upload_id, HySprint_HotEmbossing)]
    return []


def map_generic_parameters(process, data):
    parameters = []
    for col, val in data.items():
        if col in ['Notes', 'Name', RECIPE_COLUMN]:
            continue
        if pd.isna(val):
            continue
        try:
            val_float = float(val)
            parameters.append(ProcessParameter(name=col, value_number=val_float))
        except Exception:
            parameters.append(ProcessParameter(name=col, value_string=val))
    process.process_parameters = parameters


class HySprintExperimentParser(MatchingParser):
    def is_mainfile(
        self,
        filename: str,
        mime: str,
        buffer: bytes,
        decoded_buffer: str,
        compression: str = None,
    ):
        is_mainfile_super = super().is_mainfile(filename, mime, buffer, decoded_buffer, compression)
        if not is_mainfile_super:
            return False
        try:
            df = pd.read_excel(filename, header=[0, 1])
            df['Experiment Info']['Nomad ID'].dropna().to_list()
        except Exception:
            return False
        return True

    def parse(self, mainfile: str, archive: EntryArchive, logger):
        # xls = pd.ExcelFile(mainfile)
        df = pd.read_excel(mainfile, header=[0, 1])

        sample_ids = df['Experiment Info']['Nomad ID'].dropna().to_list()
        batch_id = (
            '_'.join(sample_ids[0].split('_')[1:])
            if sample_ids[0]
            .split('_')[0]
            .lower()
            .startswith('c-')  # custom sample ID format C-1_HZB_Test_1_1
            # standard sample ID format HZB_Test_1_1_C-1
            else '_'.join(sample_ids[0].split('_')[:-1])
        )
        archive.data = RawHySprintExperiment(
            processed_archive=HySprintExperimentParser.build_experiment_archives(
                df, archive, sample_ids, batch_id
            )
        )

    @staticmethod
    def build_experiment_archives(df, archive, sample_ids, batch_id):
        """Create batch, substrate, sample and process entries from an experiment table.

        `df` has the two-level header of the experiment Excel file. Also used by the
        process snapshot parser. Returns the references to all created entries.
        """
        upload_id = archive.metadata.upload_id
        archives = [map_batch(sample_ids, batch_id, upload_id, HySprint_Batch)]
        substrates = []
        substrates_col = [
            'Sample dimension',
            'Sample area [cm^2]',
            'Pixel area [cm^2]',
            'Number of pixels',
            'Notes',
            'Substrate material',
            'Substrate conductive layer',
            'Sheet Resistance [Ohms/square]',
            'Transmission [%]',
        ]
        substrates_col = [s for s in substrates_col if s in df['Experiment Info'].columns]
        for i, sub in df['Experiment Info'][substrates_col].drop_duplicates().iterrows():
            if pd.isna(sub).all():
                continue
            sub_entry = map_substrate(sub, HySprint_Substrate)
            date_val = (
                df['Experiment Info']['Date'].iloc[i] if 'Date' in df['Experiment Info'].columns else None
            )
            if date_val is not None and not pd.isna(date_val):
                date_str = str(date_val).split(' ')[0]
                for fmt in ('%d-%m-%Y', '%Y-%m-%d', '%d.%m.%Y', '%Y.%m.%d'):
                    try:
                        sub_entry.datetime = convert_datetime(date_str, datetime_format=fmt, utc=True)
                        break
                    except ValueError:
                        continue
            substrates.append((f'{i}_substrate', sub, sub_entry))

        def find_substrate(d):
            for s in substrates:
                if d.equals(s[1]):
                    return s[0]

        for i, row in df['Experiment Info'].iterrows():
            if pd.isna(row).all():
                continue
            substrate_name = find_substrate(row[substrates_col]) + '.archive.json' if substrates_col else None
            archives.append(map_basic_sample(row, substrate_name, upload_id, HySprint_Sample))

        for i, col in enumerate(df.columns.get_level_values(0).unique()):
            if col == 'Experiment Info':
                continue

            df_dropped = df[col].drop_duplicates()
            for j, row in df_dropped.iterrows():
                if row.dropna().empty:
                    continue
                lab_ids = [
                    x['Experiment Info']['Nomad ID']
                    for _, x in df[['Experiment Info', col]].iterrows()
                    if x[col].astype('object').equals(row.astype('object'))
                ]
                if 'cleaning' in col.lower():
                    archives.append(map_cleaning(i, j, lab_ids, row, upload_id, HySprint_Cleaning))

                if 'laser' in col.lower() and 'scribing' in col.lower():
                    archives.append(map_laser_scribing(i, j, lab_ids, row, upload_id, HySprint_LaserScribing))

                # Patterning steps have no 'Material name' column, so they are mapped
                # before the check below.
                archives.extend(map_patterning_step(col, i, j, lab_ids, row, upload_id))

                if 'ink' in col.lower() and 'recycling' in col.lower():
                    archives.append(
                        map_ink_recycling(i, j, lab_ids, row, upload_id, InkRecycling_RecyclingExperiment)
                    )

                if 'generic' in col.lower() and 'process' in col.lower():  # move up
                    generic_process = map_generic(i, j, lab_ids, row, upload_id, HySprint_Process)
                    map_generic_parameters(generic_process[1], row)
                    archives.append(generic_process)

                if 'annealing' in col.lower():
                    archives.append(map_annealing_class(i, j, lab_ids, row, upload_id, HySprint_Annealing))

                if pd.isna(row.get('Material name')):
                    continue

                if 'evaporation' in col.lower():
                    coevap = False
                    if 'co' in col.lower() and 'evaporation' in col.lower():
                        coevap = True
                    archives.append(
                        map_evaporation(i, j, lab_ids, row, upload_id, HySprint_Evaporation, coevap)
                    )

                if 'spin' in col.lower() and 'coating' in col.lower():
                    archives.append(map_spin_coating(i, j, lab_ids, row, upload_id, HySprint_SpinCoating))

                if 'slot' in col.lower() and 'die' in col.lower() and 'coating' in col.lower():
                    archives.append(map_sdc(i, j, lab_ids, row, upload_id, HySprint_SlotDieCoating))

                if 'sputtering' in col.lower():
                    archives.append(map_sputtering(i, j, lab_ids, row, upload_id, HySprint_Sputtering))

                if 'inkjet' in col.lower() and 'printing' in col.lower():
                    archives.append(
                        map_inkjet_printing(i, j, lab_ids, row, upload_id, HySprint_Inkjet_Printing)
                    )

                if 'ald' in col.lower():
                    archives.append(
                        map_atomic_layer_deposition(i, j, lab_ids, row, upload_id, IRIS_AtomicLayerDeposition)
                    )

                if 'blade coating' in col.lower():
                    # Use the generalized function to enrich row with product data

                    archives.append(
                        map_blade_coating(
                            i,
                            j,
                            lab_ids,
                            row,
                            upload_id,
                            HySprint_BladeCoating,
                        )
                    )

                if 'screen printing' in col.lower():
                    # Use the generalized function to enrich row with product data

                    archives.append(
                        map_screen_printing(
                            i,
                            j,
                            lab_ids,
                            row,
                            upload_id,
                            HySprint_ScreenPrinting,
                        )
                    )

        refs = []
        for subs in substrates:
            file_name = f'{subs[0]}.archive.json'
            create_archive(subs[2], archive, file_name)
            refs.append(get_reference(upload_id, file_name))

        for a in archives:
            file_name = f'{a[0]}.archive.json'
            create_archive(a[1], archive, file_name)
            refs.append(get_reference(upload_id, file_name))

        return refs
