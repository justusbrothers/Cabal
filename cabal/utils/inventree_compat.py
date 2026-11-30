# /plugins/Cabal/cabal/utils/inventree_compat.py
"""Compatibility imports for InvenTree parameter models.

Parameter/ParameterTemplate moved from ``common.models`` to
``part.models`` across InvenTree versions. Import from here so
app modules and utilities share a single definition site.
"""

try:
    from common.models import Parameter, ParameterTemplate
except ImportError:
    try:
        from part.models import Parameter, ParameterTemplate
    except ImportError:
        Parameter = None
        ParameterTemplate = None
