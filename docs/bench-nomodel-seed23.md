# Tallyman benchmark

40 statements in 20 random layouts (seed 23), model `none`, 0.5 min on a 4-core CPU.

| Measure | Result |
|---|---|
| Intact statements imported | 32 / 32 |
| ...and imported exactly (every date and amount equals the source) | 32 / 32 |
| **Corrupted statements imported** | **0 / 8** |
| Read by learned rule / heuristics / model / model hint + search / search alone | 18 / 2 / 0 / 0 / 20 |
| Model calls, first delivery of each layout | 0 |
| Model calls, second delivery of each layout | 0 |

| File | Layout | Corruption | Outcome | Read by | Model calls | Exact |
|---|---|---|---|---|---|---|
| bench_00_1_id.csv | id delim=',' dec=dot date=%d %b %Y debit_credit bal=True oc=False newest_first=True utf-8 | - | imported | search | 0 | yes |
| bench_00_2_id.csv | id delim=',' dec=dot date=%d %b %Y debit_credit bal=True oc=False newest_first=True utf-8 | - | imported | search | 0 | yes |
| bench_01_1_id.csv | id delim='\t' dec=dot date=%m/%d/%Y debit_credit bal=True oc=True newest_first=False cp1252 | - | imported | search | 0 | yes |
| bench_01_2_id.csv | id delim='\t' dec=dot date=%m/%d/%Y debit_credit bal=True oc=True newest_first=False cp1252 | - | imported | search | 0 | yes |
| bench_02_1_de.csv | de delim=',' dec=dot date=%Y-%m-%d debit_credit bal=True oc=True newest_first=False cp1252 | - | imported | search | 0 | yes |
| bench_02_2_de.csv | de delim=',' dec=dot date=%Y-%m-%d debit_credit bal=True oc=True newest_first=False cp1252 | decimal_shift | quarantined | rule | 0 | - |
| bench_03_1_en.csv | en delim=';' dec=comma date=%d.%m.%Y debit_credit bal=True oc=True newest_first=True utf-8 | - | imported | search | 0 | yes |
| bench_03_2_en.csv | en delim=';' dec=comma date=%d.%m.%Y debit_credit bal=True oc=True newest_first=True utf-8 | - | imported | rule | 0 | yes |
| bench_04_1_fr.csv | fr delim=',' dec=dot date=%m/%d/%Y signed bal=True oc=False newest_first=False cp1252 | - | imported | search | 0 | yes |
| bench_04_2_fr.csv | fr delim=',' dec=dot date=%m/%d/%Y signed bal=True oc=False newest_first=False cp1252 | - | imported | rule | 0 | yes |
| bench_05_1_es.csv | es delim=';' dec=comma date=%d/%m/%Y signed bal=False oc=True newest_first=False cp1252 | - | imported | search | 0 | yes |
| bench_05_2_es.csv | es delim=';' dec=comma date=%d/%m/%Y signed bal=False oc=True newest_first=False cp1252 | drop_row | quarantined | rule | 0 | - |
| bench_06_1_de.csv | de delim=',' dec=dot date=%d.%m.%Y signed bal=False oc=True newest_first=False cp1252 | - | imported | search | 0 | yes |
| bench_06_2_de.csv | de delim=',' dec=dot date=%d.%m.%Y signed bal=False oc=True newest_first=False cp1252 | - | imported | rule | 0 | yes |
| bench_07_1_es.csv | es delim='\t' dec=comma date=%Y-%m-%d debit_credit bal=True oc=False newest_first=True utf-8 | - | imported | search | 0 | yes |
| bench_07_2_es.csv | es delim='\t' dec=comma date=%Y-%m-%d debit_credit bal=True oc=False newest_first=True utf-8 | - | imported | rule | 0 | yes |
| bench_08_1_fr.csv | fr delim=';' dec=comma date=%Y-%m-%d signed bal=False oc=True newest_first=True cp1252 | - | imported | search | 0 | yes |
| bench_08_2_fr.csv | fr delim=';' dec=comma date=%Y-%m-%d signed bal=False oc=True newest_first=True cp1252 | - | imported | rule | 0 | yes |
| bench_09_1_nl.csv | nl delim=',' dec=dot date=%m/%d/%Y signed bal=False oc=True newest_first=True utf-8 | - | imported | search | 0 | yes |
| bench_09_2_nl.csv | nl delim=',' dec=dot date=%m/%d/%Y signed bal=False oc=True newest_first=True utf-8 | alter_amount | quarantined | rule | 0 | - |
| bench_10_1_fr.csv | fr delim='\t' dec=dot date=%Y-%m-%d signed bal=True oc=False newest_first=False cp1252 | - | imported | search | 0 | yes |
| bench_10_2_fr.csv | fr delim='\t' dec=dot date=%Y-%m-%d signed bal=True oc=False newest_first=False cp1252 | duplicate_row | quarantined | rule | 0 | - |
| bench_11_1_en.csv | en delim='\t' dec=comma date=%d.%m.%Y debit_credit bal=True oc=True newest_first=True cp1252 | - | imported | heuristic | 0 | yes |
| bench_11_2_en.csv | en delim='\t' dec=comma date=%d.%m.%Y debit_credit bal=True oc=True newest_first=True cp1252 | - | imported | rule | 0 | yes |
| bench_12_1_id.csv | id delim=';' dec=comma date=%d.%m.%Y debit_credit bal=True oc=True newest_first=True utf-8 | - | imported | search | 0 | yes |
| bench_12_2_id.csv | id delim=';' dec=comma date=%d.%m.%Y debit_credit bal=True oc=True newest_first=True utf-8 | - | imported | rule | 0 | yes |
| bench_13_1_en.csv | en delim='\t' dec=dot date=%d %b %Y signed bal=False oc=True newest_first=False cp1252 | - | imported | heuristic | 0 | yes |
| bench_13_2_en.csv | en delim='\t' dec=dot date=%d %b %Y signed bal=False oc=True newest_first=False cp1252 | alter_amount | quarantined | rule | 0 | - |
| bench_14_1_nl.csv | nl delim='\t' dec=comma date=%d/%m/%Y signed bal=True oc=False newest_first=False utf-8 | - | imported | search | 0 | yes |
| bench_14_2_nl.csv | nl delim='\t' dec=comma date=%d/%m/%Y signed bal=True oc=False newest_first=False utf-8 | - | imported | rule | 0 | yes |
| bench_15_1_de.csv | de delim=';' dec=dot date=%m/%d/%Y debit_credit bal=True oc=False newest_first=False utf-8 | - | imported | search | 0 | yes |
| bench_15_2_de.csv | de delim=';' dec=dot date=%m/%d/%Y debit_credit bal=True oc=False newest_first=False utf-8 | duplicate_row | quarantined | rule | 0 | - |
| bench_16_1_fr.csv | fr delim=';' dec=comma date=%m/%d/%Y debit_credit bal=False oc=True newest_first=False utf-8 | - | imported | search | 0 | yes |
| bench_16_2_fr.csv | fr delim=';' dec=comma date=%m/%d/%Y debit_credit bal=False oc=True newest_first=False utf-8 | - | imported | rule | 0 | yes |
| bench_17_1_nl.csv | nl delim='\t' dec=dot date=%m/%d/%Y signed bal=False oc=True newest_first=False cp1252 | - | imported | search | 0 | yes |
| bench_17_2_nl.csv | nl delim='\t' dec=dot date=%m/%d/%Y signed bal=False oc=True newest_first=False cp1252 | decimal_shift | quarantined | rule | 0 | - |
| bench_18_1_id.csv | id delim='\t' dec=dot date=%d/%m/%Y debit_credit bal=False oc=True newest_first=False utf-8 | - | imported | search | 0 | yes |
| bench_18_2_id.csv | id delim='\t' dec=dot date=%d/%m/%Y debit_credit bal=False oc=True newest_first=False utf-8 | duplicate_row | quarantined | rule | 0 | - |
| bench_19_1_nl.csv | nl delim=',' dec=dot date=%d/%m/%Y signed bal=True oc=False newest_first=True cp1252 | - | imported | search | 0 | yes |
| bench_19_2_nl.csv | nl delim=',' dec=dot date=%d/%m/%Y signed bal=True oc=False newest_first=True cp1252 | - | imported | rule | 0 | yes |
