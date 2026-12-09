# DHT_heldout1 checklist v2 (local times)

- 23:00–23:03  dry_heat      zone 3    heat_5
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 23:15–23:18  dry_heat      zone 3    heat_4
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 23:30–23:33  dry_heat      zone 3    heat_7
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 23:45–23:50  gateway_stop  AP/all    wifi_ap_off
    → Turn Wi-Fi AP OFF; leave server.py running; nodes stay up
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 00:02–00:05  dry_heat      zone 1    heat_1
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 00:17–00:22  node_unplug   zone 2    unplug_no_heat
    → Unplug this zone (no heat); keep others reporting
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 00:34–00:37  dry_heat      zone 3    heat_2
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 00:49–00:52  dry_heat      zone 2    heat_6
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 01:04–01:10  dry_heat      zone 3    heat_for_overlap
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 01:05–01:10  heat_unplug   zone 3    overlap_with_heat_for_overlap
    → Unplug this zone (heat still on); keep others reporting
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 01:22–01:26  dry_heat      zone 2    heat_3
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)

Gateway stop = Wi-Fi AP off ~5 min; server.py stays up.
