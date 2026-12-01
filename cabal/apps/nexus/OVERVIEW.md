# Nexus System Overview

## What is Nexus?

Nexus is a Django application within the Cabal system that provides comprehensive tools for processing distributor CSV files, validating UPC codes, and managing part image attachments. It serves as a bridge between external distributor data and InvenTree's inventory management system.

## Core Functionality

### CSV File Processing
- Supports both Lunar and Penguin distributor formats
- Automatically detects file structure based on headers  
- Normalizes column names across different vendor formats
- Merges duplicate entries and cleans data
- Processes special cases like bundle ratios and quantity calculations

### UPC Validation & Error Detection
- Validates UPC codes in processed data
- Identifies missing identifiers
- Provides detailed error reporting for problematic items
- Separates valid items from those with errors in Excel output

### Excel Export Generation
- Creates multi-sheet Excel files:
  - "To Add" - Items ready for import with valid data
  - "With Errors" - Items with missing UPC or retail values  
  - "To Import" - Placeholder sheet
  - "Done" - Placeholder sheet
- Automatic column width adjustment for readability
- Proper file naming with date suffixes

### Image Attachment API
- Fetches images from external URLs server-side to bypass CORS issues
- Saves images directly to Part model's image field
- Handles authentication via IsAuthenticated permission
- Error handling for missing parts or failed fetches

## Integration with InvenTree

Nexus integrates deeply with InvenTree's data models:

### Part Model Usage
- Uses `Part` model for storing product information
- Leverages `Part.image` field for attaching product images  
- Works with `Part.name`, `Part.description`, and other fields

### Session Management
The system stores processed data in Django sessions:
```python
request.session["lunar_data_frame"] = data_frame.to_json(orient="split")
request.session["file_suffix"] = clean_suffix
```

## API Endpoints

### Web Interface
- `GET /nexus/` - Main CSV upload and processing interface  
- `POST /nexus/` - POST handling for CSV file uploads

### Image Attachment API
- `POST /attach-image/` - Attach external image to part

## Data Flow Process

1. **File Upload**: User uploads distributor CSV file through web interface
2. **Vendor Detection**: System automatically detects Lunar or Penguin format  
3. **Data Processing**: File is parsed, cleaned, and normalized according to vendor rules
4. **Validation**: UPC validation identifies missing identifiers and errors
5. **Session Storage**: Processed data stored in Django session for Excel download
6. **Excel Generation**: Multi-sheet Excel file created with "To Add" and "With Errors" sheets
7. **Image Attachment**: External images can be attached via API endpoint

## Technical Implementation

Nexus is built using Django class-based views and leverages:
- Pandas for CSV processing and data manipulation
- OpenPyXL for Excel file generation  
- Requests library for external image fetching
- InvenTree's ORM for database operations
- Django sessions for temporary data storage

The system provides both web-based interaction and programmatic access for external systems to utilize its CSV processing capabilities.