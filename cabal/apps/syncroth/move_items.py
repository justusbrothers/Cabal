import logging

from django.db import transaction
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from stock.models import StockItem, StockLocation

logger = logging.getLogger("Syncroth")


class MoveStockItems(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        target_location_raw, ipn_list_raw = (
            request.data.get("location"),
            request.data.get("ipns", ""),
        )
        is_dry_run, ipns = (
            request.data.get("dry_run", False),
            [ipn.strip() for ipn in ipn_list_raw.split("\n") if ipn.strip()],
        )
        try:
            if str(target_location_raw).isdigit():
                new_location = StockLocation.objects.get(id=int(target_location_raw))
            else:
                new_location = StockLocation.objects.get(
                    name__iexact=str(target_location_raw).strip()
                )

            stock_items = StockItem.objects.filter(part__IPN__in=ipns, quantity__gt=0)
            items_list = []
            for item in stock_items:
                items_list.append({
                    "sku": item.part.IPN,
                    "old_loc": item.location.name if item.location else "No Location",
                    "new_loc": new_location.name,
                })

            if not is_dry_run:
                with transaction.atomic():
                    for item in stock_items:
                        item.move(
                            new_location,
                            notes="Bulk moved via Syncroth",
                            user=request.user,
                        )

            return Response({
                "status": "success",
                "dry_run": is_dry_run,
                "count": len(items_list),
                "items": items_list,
            })
        except StockLocation.DoesNotExist:
            return Response(
                {
                    "status": "error",
                    "message": f"Target location '{target_location_raw}' was not found.",
                },
                status=400,
            )
        except Exception as e:
            logger.error(f"Error in move_items: {e}", exc_info=True)
            return Response({"status": "error", "message": str(e)}, status=400)
