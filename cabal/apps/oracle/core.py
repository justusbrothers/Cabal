# /plugins/Cabal/cabal/apps/oracle/core.py

import logging

from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.clickjacking import xframe_options_sameorigin

from cabal.utils import lookup_ipns_by_comic_names

logger = logging.getLogger("inventree")


@method_decorator(xframe_options_sameorigin, name="dispatch")
class Oracle(View):
    """Oracle — Bulk Comic IPN Resolver & Matcher"""

    def get(self, request):
        return self.render_page(request)

    def post(self, request):
        return self.render_page(request)

    def render_page(self, request):
        context = self._get_default_context()

        if request.method == "POST":
            raw_text = request.POST.get("comic_list", "").strip()

            if raw_text:
                try:
                    # Split multiline text input into clean list of comic names
                    comic_names = [
                        line.strip() for line in raw_text.splitlines() if line.strip()
                    ]

                    logger.info(
                        f"[Oracle] Processing IPN lookup for {len(comic_names)} input titles."
                    )

                    matches = lookup_ipns_by_comic_names(comic_names)

                    context["input_text"] = raw_text
                    context["query_count"] = len(comic_names)
                    context["match_count"] = len(matches)
                    context["results"] = matches
                    context["success"] = True

                    import_message = f"✅ Scanned {len(comic_names)} queries — found {len(matches)} matching parts."
                    context["import_message"] = import_message

                    logger.info(f"[Oracle] Lookup finished. {import_message}")

                except Exception as e:
                    logger.exception(
                        "[Oracle] Critical processing error encountered during IPN lookup."
                    )
                    context["errors"].append(f"Error: {str(e)}")
            else:
                context["errors"].append(
                    "Please enter at least one comic title to scan."
                )

        return render(request, "oracle/oracle.html", context)

    def _get_default_context(self):
        return {
            "title": "Oracle - IPN Resolver",
            "errors": [],
            "success": False,
            "query_count": 0,
            "match_count": 0,
            "results": [],
            "input_text": "",
            "import_message": "",
        }
