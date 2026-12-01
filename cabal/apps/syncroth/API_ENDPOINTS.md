# Syncroth API Endpoints

Available API endpoints for the Syncroth comic inventory management system

## Main Web Interface
- `GET /syncroth/` - Main IPN processing interface
- `POST /syncroth/` - POST handling for IPN processing

## Report Generation
- `GET /syncroth/weekly-report-pdf/` - Generate printable PDF reports

## Vanguard Integration APIs
- `POST /vanguard/api/lookup-packs/` - Pack recommendation API
- `POST /vanguard/api/lookup-since/` - Date-based IPN lookup API

## Technical Implementation

The system uses Django's class-based views (`Syncroth.as_view()`) and leverages InvenTree's ORM for data access. Session management is used to maintain user state between requests, storing active IPN lists in `request.session["active_ipn_list"]`.

These endpoints provide both web-based interaction and programmatic access for external systems to utilize Syncroth's inventory management capabilities.