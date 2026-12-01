# Syncroth System Overview

This document provides an overview of the Syncroth comic inventory management system and its integration with InvenTree.

## System Components

Syncroth consists of several key components that work together to provide comprehensive inventory management:

1. **Main Syncroth Class** (`core.py`) - The core application logic that handles IPN processing, pack calculations, and export generation
2. **Data Parsers** (`parsers.py`) - Multiple format parsers for exporting data to different platforms  
3. **Helper Functions** (`helpers.py`) - Supporting utilities for parsing, calculation, and text processing
4. **PDF Generator** (`pdf.py`) - Creates printable reports and checklists
5. **Vanguard Integration** (`vanguard/lookup.py`) - API endpoints for pack recommendations and date-based lookups

## Integration with InvenTree

Syncroth integrates deeply with InvenTree's data models:

### Part Model Usage
- Uses `Part.IPN` as primary identifier for comics
- Accesses `Part.name`, `Part.description`, and `Part.image` for display information
- Leverages `Part.parameters` for metadata like WhatNot listing flags

### Stock Management  
- Integrates with `StockItem.quantity` to track available stock levels
- Calculates actual quantities using database aggregates (`Sum("quantity")`)
- Handles stock deductions for subscriber pulls and pack usage

### Parameter System
- Uses `Listed on WhatNot` parameter to flag marketplace listings
- Leverages `INVENTREE_REPORT_TEMPLATE_ID` for in-stock date tracking
- Manages pricing information through custom parameters (WhatNot Auction Price, etc.)

## Key Features

### IPN List Processing
Supports various input formats:
- Regular IPNs: `CB_IMG_ROOKEXODUS-011`
- Pack notation: `CB_IMG_ROOKEXODUS-011-5PACKABCDE`
- Subscriber pulls: `Customer Name: CB_IMG_ROOKEXODUS-011x2`

### Pack Ratio Calculations
Automatically handles complex pack ratios:
- Calculates component deductions for packs
- Supports both explicit and implicit pack ratios
- Handles subscriber pull bundles correctly

### Export Formats
Multiple export formats for different platforms:
- WhatNot marketplace (auction/buy now)
- WooCommerce 
- InvenTree native format
- Simple description-only CSV

## API Endpoints

The system exposes these Django endpoints:
- `GET /syncroth/` - Main IPN processing interface
- `POST /syncroth/` - POST handling for IPN processing
- `GET /syncroth/pdf/` - Generate printable PDF reports
- `/vanguard/api/lookup-packs/` - Vanguard pack lookup API  
- `/vanguard/api/lookup-since/` - Vanguard date lookup API

## Data Flow

1. User inputs IPN data (manual or via filters)
2. System parses and processes the input according to defined rules
3. Pack ratios are calculated and applied
4. Stock quantities are adjusted for pulls and packs
5. Data is exported in requested format (CSV, JSON, HTML)
6. PDF reports can be generated for printing

This integration provides a complete solution for managing comic inventories within InvenTree, supporting both manual entry and automated filtering while maintaining accurate stock levels and generating platform-specific exports.