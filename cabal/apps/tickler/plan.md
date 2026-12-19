# Tickler App Plan

## Objective
Extract the massager logic from convergence and create a standalone tickler app that:
1. Takes the same zip input as convergence (shipment CSVs + Comic Geeks sub-pulls CSV)
2. Processes the data through the massager pipeline
3. Produces the same output format as convergence
4. Can be used by convergence to delegate the massaging task

## Architecture
- Create a Django web app within Cabal's plugin structure
- Follow similar pattern to convergence but focused specifically on massaging functionality
- Maintain compatibility with existing convergence pipeline interface

## Key Components

### 1. Core Application Structure
- `apps/tickler/__init__.py` - App initialization and exports
- `apps/tickler/core.py` - Main view logic for the web app
- `apps/tickler/views.py` - Django views for handling requests
- `apps/tickler/urls.py` - URL routing

### 2. Logic Components
- Extract massager functionality from convergence pipeline
- Create a clean interface that can be called by convergence
- Ensure compatibility with existing input/output formats

### 3. File Structure
```
apps/tickler/
├── __init__.py
├── core.py
├── views.py
├── urls.py
├── static/
│   └── tickler/
│       └── style.css
└── templates/
    └── tickler/
        ├── base.html
        └── tickler.html
```

## Implementation Steps

1. **Setup basic app structure** - Create all necessary files and directories
2. **Extract massager logic** - Move the core massaging functionality from convergence pipeline
3. **Create web interface** - Build Django views and templates for the web app
4. **Implement URL routing** - Set up proper URL patterns for the app
5. **Integrate with convergence** - Modify convergence to use tickler's massager functionality

## Input/Output Format Compatibility

The tickler app should accept the same zip format as convergence:
- Shipments CSVs from both Lunar and Penguin distributors
- Comic Geeks sub-pulls CSV
- Output should be the same category files (hardcovers, trades, posters, bundles, issues)

## Dependencies
- Existing tools in `/tools/` directory (merged_massager.py, massager.py, penguin_massager.py)
- Django web framework components
- File processing utilities