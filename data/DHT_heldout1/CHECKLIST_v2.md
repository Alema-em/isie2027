# DHT_heldout1 checklist v2 (local times)

- 23:15–23:18  dry_heat      zone 1    heat_3
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 23:30–23:33  dry_heat      zone 1    heat_7
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 23:45–23:48  dry_heat      zone 2    heat_1
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 00:00–00:03  dry_heat      zone 1    heat_2
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 00:15–00:20  node_unplug   zone 3    unplug_no_heat
    → Unplug this zone (no heat); keep others reporting
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 00:32–00:35  dry_heat      zone 2    heat_5
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 00:47–00:51  dry_heat      zone 1    heat_6
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 01:03–01:09  dry_heat      zone 1    heat_for_overlap
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 01:04–01:09  heat_unplug   zone 1    overlap_with_heat_for_overlap
    → Unplug this zone (heat still on); keep others reporting
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 01:21–01:26  gateway_stop  AP/all    wifi_ap_off
    → Turn Wi-Fi AP OFF; leave server.py running; nodes stay up
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 01:38–01:41  dry_heat      zone 1    heat_4
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)

Gateway stop = Wi-Fi AP off ~5 min; server.py stays up.
