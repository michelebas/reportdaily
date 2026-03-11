# reportdaily

Python script to generate a daily timesheet report from ServiceNow `incident` and
`sc_req_item` tickets assigned to the current user.

## Requirements

- Python 3
- `requests` library
- Environment variables:
  - `SERVICENOW_USER`
  - `SERVICENOW_PASS`

## Usage

```bash
python3 service_now_daily_report.py
```

The script writes:

- `daily_report_YYYYMMDD.txt`
- `daily_report_YYYYMMDD.csv`
