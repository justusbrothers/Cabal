# League of Comic Geeks (LCG) Search Integration

## Overview
Added LCG search functionality to Nexus for comic book research and reference.

## Changes Made

### 1. Table Row Buttons (`_matrix_table.js`)
- **Location**: Line ~189 in `/static/cabal/js/nexus/_matrix_table.js`
- **Change**: Added LCG search button next to the existing Scan button
- **HTML**: `<button type="button" class="btn btn-sm btn-outline-secondary lcg-search-btn" data-global-index="${originalGlobalIndex}" title="Search on League of Comic Geeks">🏆 LCG</button>`

### 2. Event Handler Registration (`_matrix_table.js`)
- **Location**: Added `attachLcgButtonEvents()` function at line ~345
- **Functionality**: Attaches click event listeners to all LCG buttons
- **Integration**: Called in `renderAllRows()` alongside existing event handlers

### 3. Click Handler Implementation (`_comic_lookup.js`)
- **Location**: Added `handleLcgSearchClick()` function at end of file
- **Functionality**: 
  - Extracts comic title from row data (column 0)
  - Opens League of Comic Geeks search in new tab with encoded title
  - Includes error handling for missing data

### 4. Modal Integration (`_inventree_ingest.js`)
- **Location**: Modified modal HTML generation around line ~150
- **Change**: Added LCG search link below the existing "View on Metron" button
- **HTML**: `<a href="${lcgSearchUrl}" target="_blank" class="btn btn-sm btn-outline-success w-100 d-flex align-items-center justify-content-center gap-1 shadow-sm">🏆 Search on LCG</a>`

## Usage

### In the Table View
1. Click the 🏆 LCG button next to any comic row
2. League of Comic Geeks will open in a new tab with a search for that comic's title
3. Useful for quick reference without leaving Nexus

### In the Modal View
1. Open a comic's scan modal by clicking the 🔍 Scan button
2. Below the "View on Metron" link, click "Search on LCG"
3. League of Comic Geeks will open with search results for that specific comic

## Technical Details

- **URL Format**: `https://leagueofcomicgeeks.com/search?q={encoded_title}`
- **Encoding**: Uses JavaScript's `encodeURIComponent()` for proper URL encoding
- **Target**: Opens in new tab (`_blank`) to avoid navigating away from Nexus
- **Fallback**: If title is empty, shows alert and logs warning to console

## Testing
All implementation components verified:
- ✓ LCG button HTML present in matrix table
- ✓ Event handler function created and registered
- ✓ Click handler function implemented
- ✓ Modal LCG link added successfully

## Future Enhancements
Potential improvements could include:
- Adding UPC-based search if LCG supports it
- Caching recent searches for quick access
- Integrating LCG ratings or data into the modal view