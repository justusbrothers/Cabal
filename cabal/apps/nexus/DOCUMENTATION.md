# Nexus Documentation

## Overview

Nexus is a Django application within the Cabal system that provides tools for processing distributor CSV files, validating UPC codes, and managing part image attachments. It serves as a bridge between external distributor data and InvenTree's inventory management system.

## Key Components

### 1. Main Nexus Class (`core.py`)
The core functionality is implemented in the `Nexus` class which handles:
- CSV file uploads and processing
- UPC validation and error detection
- Data cleaning and normalization
- Excel download generation with multiple sheets
- Session-based data management

### 2. CSV Processing (`csv.py`)
Handles parsing of distributor files from different vendors:
- Supports both Lunar and Penguin distributor formats
- Automatically detects file structure based on headers
- Normalizes column names across different vendor formats
- Merges duplicate entries and cleans data
- Processes special cases like bundle ratios and quantity calculations

### 3. Excel Generation (`excel.py`)
Generates downloadable Excel files with multiple sheets:
- "To Add" - Items ready for import with valid data
- "With Errors" - Items with missing UPC or retail values  
- "To Import" - Placeholder sheet
- "Done" - Placeholder sheet

### 4. Image Attachment (`attach_image.py`)
Provides API endpoint for attaching external images to InvenTree parts:
- Fetches images from external URLs server-side to bypass CORS issues
- Saves images directly to Part model's image field
- Handles authentication and error cases

## Integration with InvenTree

Nexus integrates with InvenTree's core models:

### Part Model Usage
- Uses `Part` model for storing product information
- Leverages `Part.image` field for attaching product images  
- Integrates with `Part.IPN` for part identification (though not directly used in Nexus)
- Works with `Part.name`, `Part.description`, and other fields

### Session Management
The system stores processed data in Django sessions:
```python
request.session["lunar_data_frame"] = data_frame.to_json(orient="split")
request.session["file_suffix"] = clean_suffix
```

## Key Features

### 1. Multi-Vendor Support
Supports both Lunar and Penguin distributor formats:
- Automatically detects vendor type from file headers
- Normalizes different column structures to common format
- Handles vendor-specific data processing rules

### 2. Data Cleaning and Validation
- Cleans text fields using `clean_text` utility function
- Validates UPC codes and identifies missing identifiers
- Processes bundle ratios and quantity calculations
- Merges duplicate entries based on unique keys

### 3. Excel Export Generation
Creates multi-sheet Excel files:
- "To Add" sheet with valid items ready for import
- "With Errors" sheet with problematic items
- Automatic column width adjustment for readability
- Proper file naming with date suffixes

### 4. Image Attachment API
Provides REST endpoint for attaching external images:
- Server-side image fetching to bypass CORS
- Direct saving to Part.image field
- Authentication required via IsAuthenticated permission
- Error handling for missing parts or failed fetches

## Usage Patterns

### 1. CSV Upload Process
1. User uploads distributor CSV file through web interface
2. System detects vendor type (Lunar/Penguin) 
3. File is parsed and cleaned according to vendor rules
4. UPC validation occurs with missing identifier detection
5. Processed data stored in session for Excel download

### 2. Excel Download
1. User clicks "Download Excel" after processing
2. System retrieves processed DataFrame from session
3. Data split into "To Add" and "With Errors" sheets
4. Multiple sheets generated with proper formatting
5. File downloaded to user's browser

### 3. Image Attachment
1. API call sent with part_id and image_url
2. System fetches image from external URL server-side
3. Image saved directly to Part model's image field
4. Response returned indicating success or failure

## API Endpoints

### Main Web Interface
- `GET /nexus/` - Main CSV upload and processing interface  
- `POST /nexus/` - POST handling for CSV file uploads

### Image Attachment API
- `POST /attach-image/` - Attach external image to part

## Data Flow

1. User uploads distributor CSV file
2. System detects vendor type and processes accordingly
3. Data is cleaned, normalized, and validated
4. UPC validation identifies missing identifiers  
5. Processed data stored in session
6. Excel download generated with multiple sheets
7. Images can be attached via API endpoint

## Technical Details

### Parameters Used
- `csv_file` - Uploaded CSV file for processing
- `file_suffix` - Date-based suffix for Excel filename
- `download` - Parameter to trigger Excel download (value: "excel")

### Data Models Integration
The system works with:
- `Part` model for product information
- Django sessions for temporary data storage

### Error Handling
Comprehensive error handling includes:
- File parsing errors
- Missing or invalid data
- Network issues when fetching images  
- Authentication failures
- Database access errors