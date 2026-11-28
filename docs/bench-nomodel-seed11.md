# Tallyman benchmark

40 statements in 20 random layouts (seed 11), model `none`, 0.4 min on a 4-core CPU.

| Measure | Result |
|---|---|
| Intact statements imported | 28 / 28 |
| ...and imported exactly (every date and amount equals the source) | 28 / 28 |
| **Corrupted statements imported** | **0 / 12** |
| Read by learned rule / heuristics / model / model hint + search / search alone | 21 / 3 / 0 / 0 / 16 |
| Model calls, first delivery of each layout | 0 |
| Model calls, second delivery of each layout | 0 |

| File | Layout | Corruption | Outcome | Read by | Model calls | Exact |
|---|---|---|---|---|---|---|
| bench_00_1_id.csv | id delim='\t' dec=comma date=%m/%d/%Y debit_credit bal=True oc=False newest_first=False utf-8 | - | imported | search | 0 | yes |
| bench_00_2_id.csv | id delim='\t' dec=comma date=%m/%d/%Y debit_credit bal=True oc=False newest_first=False utf-8 | - | imported | rule | 0 | yes |
| bench_01_1_en.csv | en delim=',' dec=dot date=%d/%m/%Y debit_credit bal=True oc=True newest_first=False utf-8 | - | imported | heuristic | 0 | yes |
| bench_01_2_en.csv | en delim=',' dec=dot date=%d/%m/%Y debit_credit bal=True oc=True newest_first=False utf-8 | alter_amount | quarantined | rule | 0 | - |
| bench_02_1_en.csv | en delim='\t' dec=dot date=%d.%m.%Y signed bal=False oc=True newest_first=False cp1252 | - | imported | heuristic | 0 | yes |
| bench_02_2_en.csv | en delim='\t' dec=dot date=%d.%m.%Y signed bal=False oc=True newest_first=False cp1252 | flip_sign | quarantined | rule | 0 | - |
| bench_03_1_es.csv | es delim=',' dec=dot date=%d/%m/%Y debit_credit bal=True oc=True newest_first=False utf-8 | - | imported | search | 0 | yes |
| bench_03_2_es.csv | es delim=',' dec=dot date=%d/%m/%Y debit_credit bal=True oc=True newest_first=False utf-8 | decimal_shift | quarantined | rule | 0 | - |
| bench_04_1_de.csv | de delim=';' dec=dot date=%d %b %Y signed bal=False oc=True newest_first=True utf-8 | - | imported | search | 0 | yes |
| bench_04_2_de.csv | de delim=';' dec=dot date=%d %b %Y signed bal=False oc=True newest_first=True utf-8 | - | imported | rule | 0 | yes |
| bench_05_1_it.csv | it delim=';' dec=comma date=%m/%d/%Y signed bal=False oc=True newest_first=False utf-8 | - | imported | search | 0 | yes |
| bench_05_2_it.csv | it delim=';' dec=comma date=%m/%d/%Y signed bal=False oc=True newest_first=False utf-8 | flip_sign | quarantined | rule | 0 | - |
| bench_06_1_fr.csv | fr delim='\t' dec=comma date=%d/%m/%Y signed bal=True oc=True newest_first=True utf-8 | - | imported | search | 0 | yes |
| bench_06_2_fr.csv | fr delim='\t' dec=comma date=%d/%m/%Y signed bal=True oc=True newest_first=True utf-8 | alter_amount | quarantined | rule | 0 | - |
| bench_07_1_nl.csv | nl delim='\t' dec=dot date=%Y-%m-%d debit_credit bal=True oc=True newest_first=False utf-8 | - | imported | search | 0 | yes |
| bench_07_2_nl.csv | nl delim='\t' dec=dot date=%Y-%m-%d debit_credit bal=True oc=True newest_first=False utf-8 | - | imported | rule | 0 | yes |
| bench_08_1_id.csv | id delim='\t' dec=comma date=%d/%m/%Y debit_credit bal=True oc=False newest_first=False utf-8 | - | imported | rule | 0 | yes |
| bench_08_2_id.csv | id delim='\t' dec=comma date=%d/%m/%Y debit_credit bal=True oc=False newest_first=False utf-8 | decimal_shift | quarantined | rule | 0 | - |
| bench_09_1_es.csv | es delim='\t' dec=dot date=%d/%m/%Y debit_credit bal=False oc=True newest_first=False cp1252 | - | imported | search | 0 | yes |
| bench_09_2_es.csv | es delim='\t' dec=dot date=%d/%m/%Y debit_credit bal=False oc=True newest_first=False cp1252 | - | imported | rule | 0 | yes |
| bench_10_1_es.csv | es delim=';' dec=dot date=%d.%m.%Y signed bal=True oc=True newest_first=False cp1252 | - | imported | search | 0 | yes |
| bench_10_2_es.csv | es delim=';' dec=dot date=%d.%m.%Y signed bal=True oc=True newest_first=False cp1252 | - | imported | rule | 0 | yes |
| bench_11_1_es.csv | es delim='\t' dec=comma date=%d %b %Y debit_credit bal=False oc=True newest_first=False utf-8 | - | imported | search | 0 | yes |
| bench_11_2_es.csv | es delim='\t' dec=comma date=%d %b %Y debit_credit bal=False oc=True newest_first=False utf-8 | alter_amount | quarantined | rule | 0 | - |
| bench_12_1_nl.csv | nl delim=';' dec=dot date=%Y-%m-%d signed bal=True oc=False newest_first=False utf-8 | - | imported | search | 0 | yes |
| bench_12_2_nl.csv | nl delim=';' dec=dot date=%Y-%m-%d signed bal=True oc=False newest_first=False utf-8 | alter_amount | quarantined | rule | 0 | - |
| bench_13_1_nl.csv | nl delim=';' dec=comma date=%d/%m/%Y debit_credit bal=True oc=True newest_first=False cp1252 | - | imported | search | 0 | yes |
| bench_13_2_nl.csv | nl delim=';' dec=comma date=%d/%m/%Y debit_credit bal=True oc=True newest_first=False cp1252 | drop_row | quarantined | rule | 0 | - |
| bench_14_1_en.csv | en delim=';' dec=dot date=%Y-%m-%d debit_credit bal=True oc=False newest_first=False utf-8 | - | imported | heuristic | 0 | yes |
| bench_14_2_en.csv | en delim=';' dec=dot date=%Y-%m-%d debit_credit bal=True oc=False newest_first=False utf-8 | - | imported | rule | 0 | yes |
| bench_15_1_it.csv | it delim=',' dec=dot date=%d %b %Y signed bal=True oc=False newest_first=False cp1252 | - | imported | search | 0 | yes |
| bench_15_2_it.csv | it delim=',' dec=dot date=%d %b %Y signed bal=True oc=False newest_first=False cp1252 | - | imported | rule | 0 | yes |
| bench_16_1_it.csv | it delim='\t' dec=dot date=%d %b %Y signed bal=False oc=True newest_first=False utf-8 | - | imported | search | 0 | yes |
| bench_16_2_it.csv | it delim='\t' dec=dot date=%d %b %Y signed bal=False oc=True newest_first=False utf-8 | duplicate_row | quarantined | rule | 0 | - |
| bench_17_1_de.csv | de delim=',' dec=dot date=%Y-%m-%d debit_credit bal=True oc=True newest_first=False utf-8 | - | imported | search | 0 | yes |
| bench_17_2_de.csv | de delim=',' dec=dot date=%Y-%m-%d debit_credit bal=True oc=True newest_first=False utf-8 | - | imported | rule | 0 | yes |
| bench_18_1_it.csv | it delim='\t' dec=dot date=%d %b %Y signed bal=True oc=False newest_first=True cp1252 | - | imported | search | 0 | yes |
| bench_18_2_it.csv | it delim='\t' dec=dot date=%d %b %Y signed bal=True oc=False newest_first=True cp1252 | duplicate_row | quarantined | rule | 0 | - |
| bench_19_1_id.csv | id delim=',' dec=dot date=%d/%m/%Y signed bal=True oc=False newest_first=True cp1252 | - | imported | search | 0 | yes |
| bench_19_2_id.csv | id delim=',' dec=dot date=%d/%m/%Y signed bal=True oc=False newest_first=True cp1252 | alter_amount | quarantined | rule | 0 | - |
