#!/bin/bash
# Automated weekly Whatnot show preparation script
# This should be run every Wednesday morning

# Set working directory
cd /home/b/Sites/justusbrothers.shop/Cabal/cabal

# Activate virtual environment if needed
# source /path/to/your/venv/bin/activate

# Log the start time 
echo "Starting automated Whatnot show preparation at $(date)" >> /var/log/whatnot_automation.log

# Run the Python automation script  
python3 scripts/weekly_whatnot_auto.py

# Check if it was successful
if [ $? -eq 0 ]; then
    echo "Automated Whatnot show preparation completed successfully at $(date)" >> /var/log/whatnot_automation.log
else
    echo "ERROR: Automated Whatnot show preparation failed at $(date)" >> /var/log/whatnot_automation.log
fi

# Optional: Send email notification or other alerts