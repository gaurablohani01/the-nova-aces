from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .forms import OrderForm
from .models import CropListing, Order, OrderReview, Profile
from .services import _build_fertilizer_guidance, get_allowed_order_statuses, recommend_crop_ltp_range


class FertilizerGuidanceTests(SimpleTestCase):
    def test_build_fertilizer_guidance_includes_crop_and_season(self):
        soil = {
            'ph': '6.2',
            'organic_matter': '2.4',
            'total_nitrogen': '0.10',
            'potassium': '120',
            'p2o5': '24',
            'boron': '0.7',
            'zinc': '1.2',
            'sand': '45',
            'clay': '30',
            'slit': '25',
        }
        fertilizer = {
            'maize': {
                'basal': {'NPK': '10-20-10'},
                'topdress': {'Urea': '50 kg/ha'},
            }
        }

        guidance = _build_fertilizer_guidance(soil, fertilizer, season='monsoon')

        self.assertIn('maize', guidance.lower())
        self.assertIn('monsoon', guidance.lower())
        self.assertTrue(guidance)


class RecommendCropLtpRangeTests(SimpleTestCase):
    @patch('marketplace.services.generate_chat_response')
    def test_recommend_crop_ltp_range_parses_ai_response(self, mock_generate):
        mock_generate.return_value = '{"ltp": 82.5, "min_bid": 80, "max_bid": 85}'

        min_bid, max_bid = recommend_crop_ltp_range('Maize harvest', Decimal('80.00'), 'Maize')

        self.assertEqual(min_bid, Decimal('80.00'))
        self.assertEqual(max_bid, Decimal('85.00'))

    @patch('marketplace.services.generate_chat_response')
    def test_recommend_crop_ltp_range_falls_back_if_ai_returns_invalid_json(self, mock_generate):
        mock_generate.return_value = 'unable to parse'

        min_bid, max_bid = recommend_crop_ltp_range('Maize harvest', Decimal('80.00'), 'Maize')

        self.assertEqual(min_bid, Decimal('72.00'))
        self.assertEqual(max_bid, Decimal('88.00'))


class ReviewPermissionTests(TestCase):
    def setUp(self):
        self.farmer = User.objects.create_user(username='farmer1', password='testpass123')
        self.supplier = User.objects.create_user(username='supplier1', password='testpass123')
        self.farmer.profile.role = Profile.Role.FARMER
        self.farmer.profile.save()
        self.supplier.profile.role = Profile.Role.SUPPLIER
        self.supplier.profile.save()

        self.listing = CropListing.objects.create(
            farmer=self.farmer,
            title='Maize harvest',
            crop_type='Maize',
            quantity_available=Decimal('100.00'),
            unit='kg',
            price_per_unit=Decimal('80.00'),
            location='Kathmandu',
            harvest_date='2026-08-10',
            description='Fresh harvest',
        )
        self.order = Order.objects.create(
            listing=self.listing,
            supplier=self.supplier,
            farmer=self.farmer,
            quantity=Decimal('20.00'),
            offered_price=Decimal('80.00'),
            total_amount=Decimal('1600.00'),
            status=Order.Status.COMPLETED,
        )

    def test_supplier_can_submit_review(self):
        self.order.status = Order.Status.CONFIRMED
        self.order.save(update_fields=['status'])

        self.client.force_login(self.supplier)
        response = self.client.post(
            reverse('submit_review', args=[self.order.id]),
            {'rating': '5', 'comment': 'Great service'},
        )

        self.assertRedirects(response, reverse('dashboard'))
        self.assertTrue(OrderReview.objects.filter(order=self.order, reviewer=self.supplier).exists())

    def test_pending_order_cannot_be_reviewed(self):
        self.order.status = Order.Status.PENDING
        self.order.save(update_fields=['status'])

        self.client.force_login(self.supplier)
        response = self.client.post(
            reverse('submit_review', args=[self.order.id]),
            {'rating': '5', 'comment': 'Great service'},
        )

        self.assertRedirects(response, reverse('dashboard'))
        self.assertFalse(OrderReview.objects.filter(order=self.order, reviewer=self.supplier).exists())

    def test_farmer_cannot_submit_review(self):
        self.client.force_login(self.farmer)
        response = self.client.post(
            reverse('submit_review', args=[self.order.id]),
            {'rating': '5', 'comment': 'Great service'},
        )

        self.assertRedirects(response, reverse('dashboard'))
        self.assertFalse(OrderReview.objects.filter(order=self.order, reviewer=self.farmer).exists())

    def test_allowed_statuses_follow_step_by_step_supplier_flow(self):
        self.order.status = Order.Status.CONFIRMED
        self.order.save(update_fields=['status'])

        supplier_statuses = get_allowed_order_statuses(self.order, self.supplier)
        farmer_statuses = get_allowed_order_statuses(self.order, self.farmer)

        self.assertEqual(supplier_statuses, [Order.Status.IN_TRANSIT])
        self.assertEqual(farmer_statuses, [])

    def test_delivery_completion_requires_staff(self):
        self.order.status = Order.Status.DELIVERED
        self.order.save(update_fields=['status'])

        supplier_statuses = get_allowed_order_statuses(self.order, self.supplier)
        farmer_statuses = get_allowed_order_statuses(self.order, self.farmer)

        self.assertEqual(supplier_statuses, [])
        self.assertEqual(farmer_statuses, [])

    def test_public_orders_reviews_page_is_accessible_without_login(self):
        response = self.client.get(reverse('public_orders_reviews'))

        self.assertEqual(response.status_code, 200)

    def test_order_form_rejects_bid_outside_price_bounds(self):
        form = OrderForm(
            data={
                'quantity': '10',
                'offered_price': '95.00',
                'requested_delivery_date': '2026-09-01',
            },
            listing=self.listing,
            price_bounds=(Decimal('80.00'), Decimal('90.00')),
        )
        self.assertFalse(form.is_valid())
        self.assertIn('offered_price', form.errors)
