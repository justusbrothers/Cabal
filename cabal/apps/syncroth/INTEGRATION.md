# Syncroth Integration with InvenTree

## Overview

Syncroth is a Django application that provides comprehensive comic inventory management capabilities. It integrates directly with InvenTree's data models to offer tools for managing IPN lists, processing pack ratios, and generating various export formats.

## Core Functionality

### IPN List Processing
- Supports regular IPNs like `CB_IMG_ROOKEXODUS-011`
- Handles pack notation such as `CB_IMG_ROOKEXODUS-011-5PACKABCDE` 
- Processes subscriber pulls with customer-specific quantities (e.g., `Customer1: CB_IMG_ROOKEXODUS-011x2`)

### Pack Ratio Calculations
- Automatically calculates component deductions for packs
- Supports both explicit and implicit pack ratios  
- Handles complex subscriber pull bundles correctly

### Export Formats
- WhatNot marketplace format (auction/buy now)
- WooCommerce export format
- InvenTree native format
- Simple description-only CSV

### Filtering Capabilities
- Location-based filtering (`location` parameter)
- In-stock date filtering (`in_stock_date` parameter)  
- WhatNot-only listings (`whatnot_only` parameter)

### Report Generation
- PDF reports for printable game day strategy
- Pull checklists for ratio books
- Pack assembly instructions

## Integration with InvenTree Models

### Part Model Usage
- Uses `Part.IPN` as primary identifier for comics
- Accesses `Part.name`, `Part.description`, and `Part.image` for display
- Leverages `Part.parameters` for metadata like WhatNot listing flags

### Stock Management
- Integrates with `StockItem.quantity` to track available stock levels
- Calculates actual quantities using database aggregates (`Sum("quantity")`)
- Handles stock deductions for subscriber pulls and pack usage

### Parameter System Integration
- Uses `Listed on WhatNot` parameter to flag marketplace listings
- Leverages `INVENTREE_REPORT_TEMPLATE_ID` for in-stock date tracking
- Manages pricing information through custom parameters (WhatNot Auction Price, etc.)

## API Endpoints

The system exposes these Django endpoints:
- `GET /syncroth/` - Main IPN processing interface
- `POST /syncroth/` - POST handling for IPN processing  
- `GET /syncroth/pdf/` - Generate printable PDF reports

## Data Flow Process

1. User inputs IPN list (manual or via filters)
2. System parses and processes the input according to defined rules  
3. Pack ratios are calculated and applied
4. Stock quantities are adjusted for pulls and packs
5. Data is exported in requested format (CSV, JSON, HTML)
6. PDF reports can be generated for printing

## Technical Implementation

The system operates through Django class-based views with endpoints at `/syncroth/` and `/syncroth/pdf/` for web access. It leverages InvenTree's ORM directly to:
- Query parts by IPN patterns
- Filter by location and date parameters
- Calculate stock levels using database aggregations  
- Manage session data for continuity between requests

This integration provides a complete solution for managing comic inventories within InvenTree, supporting both manual entry and automated filtering while maintaining accurate stock levels and generating platform-specific exports.