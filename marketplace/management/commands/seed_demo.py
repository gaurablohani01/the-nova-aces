from datetime import date, timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

from marketplace.models import CropListing, Order, OrderStatusLog, Profile


class Command(BaseCommand):
    help = 'Seed demo users, listings, and orders for the Micro-Yield AI marketplace.'

    def handle(self, *args, **options):
        farmer, _ = User.objects.get_or_create(username='farmer_demo', defaults={'email': 'farmer@example.com'})
        farmer.set_password('password123')
        farmer.save()
        farmer.profile.role = Profile.Role.FARMER
        farmer.profile.full_name = 'Demo Farmer'
        farmer.profile.location = 'Chitwan'
        farmer.profile.farm_name = 'Green Horizon Farm'
        farmer.profile.save()

        supplier, _ = User.objects.get_or_create(username='supplier_demo', defaults={'email': 'supplier@example.com'})
        supplier.set_password('password123')
        supplier.save()
        supplier.profile.role = Profile.Role.SUPPLIER
        supplier.profile.full_name = 'Demo Supplier'
        supplier.profile.location = 'Kathmandu'
        supplier.profile.save()

        listing, _ = CropListing.objects.get_or_create(
            farmer=farmer,
            title='Organic Tomatoes Bulk Batch',
            defaults={
                'crop_type': 'Tomatoes',
                'quantity_available': 800,
                'unit': 'kg',
                'price_per_unit': 1.35,
                'location': 'Chitwan',
                'harvest_date': date.today() + timedelta(days=18),
                'description': 'Handpicked greenhouse tomatoes ready for restaurants and hotels.',
                'photo_url': 'https://images.unsplash.com/photo-1592924357228-91a4daadcfea?auto=format&fit=crop&w=1200&q=80',
            },
        )

        order, created = Order.objects.get_or_create(
            listing=listing,
            supplier=supplier,
            farmer=farmer,
            defaults={
                'quantity': 250,
                'offered_price': 1.40,
                'total_amount': 350,
                'status': Order.Status.PENDING,
                'tracking_note': 'Awaiting farmer review',
            },
        )
        if created:
            OrderStatusLog.objects.create(order=order, status=order.status, note='Seeded order', updated_by=supplier)

        self.stdout.write(self.style.SUCCESS('Demo marketplace data loaded.'))