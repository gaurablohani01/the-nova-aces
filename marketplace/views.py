from decimal import Decimal
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Sum
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.core.files.storage import default_storage
import base64

from .forms import CropAdvisoryForm, ListingForm, OrderForm, OrderReviewForm, RecommendationForm, SignupForm, SoilAnalysisForm, TrackingUpdateForm, WeatherAlertForm, ChatForm
from .constants import DISTRICT_COORDINATES
from .models import CropListing, Order, OrderReview, OrderStatusLog, Profile, YieldRecommendation, Conversation, ChatMessage
from .services import generate_crop_guidance, generate_soil_insight, generate_weather_alert, generate_yield_insight, get_allowed_order_statuses, generate_chat_response, recommend_crop_ltp_range, recommend_crop_ltp_details


def _role(request):
	if request.user.is_authenticated and hasattr(request.user, 'profile'):
		return request.user.profile.role
	return None


def home(request):
	featured_listings = CropListing.objects.filter(is_active=True).select_related('farmer')[:6]
	featured_with_reviews = []
	for listing in featured_listings:
		reviews = OrderReview.objects.filter(order__listing=listing)
		rating_avg = round(sum(review.rating for review in reviews) / len(reviews), 1) if reviews else None
		featured_with_reviews.append({
			'listing': listing,
			'review_avg': rating_avg,
			'review_count': len(reviews),
		})
	stats = {
		'farmers': Profile.objects.filter(role=Profile.Role.FARMER).count(),
		'suppliers': Profile.objects.filter(role=Profile.Role.SUPPLIER).count(),
		'orders': Order.objects.count(),
		'completed': Order.objects.filter(status=Order.Status.COMPLETED).count(),
	}
	return render(request, 'marketplace/home.html', {
		'featured_listings': featured_with_reviews,
		'stats': stats,
		'role': _role(request),
	})


def signup_view(request):
	if request.user.is_authenticated:
		return redirect('dashboard')
	form = SignupForm(request.POST or None)
	if request.method == 'POST' and form.is_valid():
		user = form.save()
		login(request, user)
		messages.success(request, 'Account created successfully.')
		return redirect('dashboard')
	return render(request, 'marketplace/signup.html', {'form': form})


@login_required
def dashboard(request):
	profile = request.user.profile
	if profile.role == Profile.Role.FARMER:
		# Show farmer's own listings and active listings created by suppliers so farmers can respond
		listings = CropListing.objects.filter(
			Q(farmer=request.user) | Q(farmer__profile__role=Profile.Role.SUPPLIER, is_active=True)
		).order_by('-is_active', '-created_at')
		incoming_orders = Order.objects.filter(farmer=request.user).select_related('listing', 'supplier').order_by('-created_at')
	else:
		listings = CropListing.objects.filter(is_active=True).select_related('farmer').order_by('-created_at')
		incoming_orders = Order.objects.filter(supplier=request.user).select_related('listing', 'farmer').order_by('-created_at')

	listing_cards = []
	for listing in listings:
		reviews = OrderReview.objects.filter(order__listing=listing)
		rating_avg = round(sum(review.rating for review in reviews) / len(reviews), 1) if reviews else None
		review_comments = list(reviews.order_by('-created_at')[:3].values_list('comment', flat=True))
		listing_cards.append({
			'listing': listing,
			'review_avg': rating_avg,
			'review_count': len(reviews),
			'review_comments': [comment for comment in review_comments if comment],
		})

	order_cards = []
	for order in incoming_orders:
		reviews = order.reviews.all()
		rating_avg = round(sum(review.rating for review in reviews) / len(reviews), 1) if reviews else None
		# Ensure farmers see the natural pending options (confirm/cancel)
		allowed = get_allowed_order_statuses(order, request.user)
		if request.user == order.farmer and order.status == Order.Status.PENDING:
			# Guarantee confirm + cancel are visible to the listing owner
			for opt in (Order.Status.CONFIRMED, Order.Status.CANCELLED):
				if opt not in allowed:
					allowed.append(opt)

		order_cards.append({
			'order': order,
			'allowed_statuses': allowed,
			'review_avg': rating_avg,
			'review_count': len(reviews),
		})

	recommendation_form = RecommendationForm(initial={'season': 'Dry season'})
	recommendations = YieldRecommendation.objects.filter(farmer=request.user).order_by('-created_at')[:5]
	weather_alert = generate_weather_alert(profile.location or 'Kathmandu')
	fulfillment_chart = {
		'labels': ['Pending', 'Confirmed', 'In transit', 'Delivered', 'Completed'],
		'data': [
			incoming_orders.filter(status=Order.Status.PENDING).count(),
			incoming_orders.filter(status=Order.Status.CONFIRMED).count(),
			incoming_orders.filter(status=Order.Status.IN_TRANSIT).count(),
			incoming_orders.filter(status=Order.Status.DELIVERED).count(),
			incoming_orders.filter(status=Order.Status.COMPLETED).count(),
		],
	}

	return render(request, 'marketplace/dashboard.html', {
		'profile': profile,
		'listings': listing_cards,
		'incoming_orders': incoming_orders,
		'order_cards': order_cards,
		'listing_form': ListingForm(),
		'order_form': OrderForm(),
		'recommendation_form': recommendation_form,
		'recommendations': recommendations,
		'weather_alert': weather_alert,
		'status_choices': Order.Status.choices,
		'fulfillment_chart': fulfillment_chart,
		'counts': {
			'open_orders': incoming_orders.exclude(status__in=[Order.Status.COMPLETED, Order.Status.CANCELLED, Order.Status.DENIED]).count(),
			'active_listings': listings.count(),
			'revenue': incoming_orders.filter(status=Order.Status.COMPLETED).aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00'),
		},
	})


def public_orders_reviews(request):
	orders = Order.objects.filter(status__in=[Order.Status.CONFIRMED, Order.Status.IN_TRANSIT, Order.Status.DELIVERED, Order.Status.COMPLETED]).select_related('listing', 'supplier', 'farmer').order_by('-created_at')
	order_cards = []
	for order in orders:
		reviews = order.reviews.all()
		rating_avg = round(sum(review.rating for review in reviews) / len(reviews), 1) if reviews else None
		order_cards.append({
			'order': order,
			'review_avg': rating_avg,
			'review_count': len(reviews),
			'reviews': reviews[:5],
		})
	return render(request, 'marketplace/public_orders_reviews.html', {'orders': order_cards})





@login_required
def orders_listings_view(request):
	profile = request.user.profile
	if request.user.is_staff:
		listings = CropListing.objects.select_related('farmer').order_by('-created_at')
		orders = Order.objects.filter(
			Q(farmer=request.user) | Q(supplier=request.user)
		).select_related('listing', 'supplier', 'farmer').order_by('-created_at')
	elif profile.role == Profile.Role.FARMER:
		# Farmers should see supplier-created active listings to respond to requests
		listings = CropListing.objects.filter(
			Q(farmer=request.user) | Q(farmer__profile__role=Profile.Role.SUPPLIER, is_active=True)
		).select_related('farmer').order_by('-created_at')
		orders = Order.objects.filter(farmer=request.user).select_related('listing', 'supplier').order_by('-created_at')
	else:
		listings = CropListing.objects.filter(is_active=True).select_related('farmer').order_by('-created_at')
		orders = Order.objects.filter(supplier=request.user).select_related('listing', 'farmer').order_by('-created_at')

	orders_with_reviews = []
	for order in orders:
		reviews = order.reviews.all()
		rating_avg = round(sum(review.rating for review in reviews) / len(reviews), 1) if reviews else None
		orders_with_reviews.append({
			'order': order,
			'review_avg': rating_avg,
			'review_count': len(reviews),
		})

	return render(request, 'marketplace/orders_listings.html', {
		'profile': profile,
		'listings': listings,
		'orders': orders_with_reviews,
		'counts': {
			'total_listings': listings.count(),
			'total_orders': orders.count(),
			'total_value': orders.aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00'),
		},
	})


@login_required
def create_listing(request):
	# Allow farmers and suppliers to create listings (suppliers may list as well)
	if request.user.profile.role not in (Profile.Role.FARMER, Profile.Role.SUPPLIER):
		messages.error(request, 'Only farmers or suppliers can create crop listings.')
		return redirect('dashboard')

	price_bounds = None
	recommended_price = None
	if request.method == 'POST':
		form = ListingForm(request.POST or None)
		if 'recommend_price' in request.POST:
			title = request.POST.get('title', '')
			crop_type = request.POST.get('crop_type', '')
			current_price = request.POST.get('price_per_unit', '')
			details = None
			try:
				details = recommend_crop_ltp_details(title, current_price, crop_type)
			except Exception:
				details = None
			if details:
				price_bounds = (details['min_bid'], details['max_bid'])
				recommended_price = details['ltp']
			form = ListingForm(request.POST or None, price_bounds=price_bounds)
			return render(request, 'marketplace/listing_form.html', {
				'form': form,
				'price_bounds': price_bounds,
				'recommended_price': recommended_price,
			})
		if form.is_valid():
			listing = form.save(commit=False)
			listing.farmer = request.user
			listing.save()
			messages.success(request, 'Crop listing published.')
			return redirect('dashboard')
	else:
		form = ListingForm()

	return render(request, 'marketplace/listing_form.html', {
		'form': form,
		'price_bounds': price_bounds,
		'recommended_price': recommended_price,
	})

@login_required
def place_order(request, listing_id):
	listing = get_object_or_404(CropListing, pk=listing_id, is_active=True)
	# If listing owner is a farmer, only suppliers can place orders (supplier buys from farmer).
	# If listing owner is a supplier (a supplier-created request/listing), allow farmers to respond.
	owner_role = listing.farmer.profile.role if hasattr(listing.farmer, 'profile') else None
	if owner_role == Profile.Role.FARMER:
		allowed_role = Profile.Role.SUPPLIER
		err = 'Only suppliers can place orders.'
	else:
		allowed_role = Profile.Role.FARMER
		err = 'Only farmers can place orders on this listing.'

	if request.user.profile.role != allowed_role:
		messages.error(request, err)
		return redirect('dashboard')

	price_bounds = None
	try:
		price_bounds = recommend_crop_ltp_range(listing.title, listing.price_per_unit, listing.crop_type)
	except Exception:
		price_bounds = None
	form = OrderForm(request.POST or None, listing=listing, price_bounds=price_bounds)
	if request.method == 'POST' and form.is_valid():
		order = form.save(commit=False)
		with transaction.atomic():
			listing = CropListing.objects.select_for_update().get(pk=listing_id)
			if order.quantity > listing.quantity_available:
				form.add_error('quantity', f'Only {listing.quantity_available} {listing.unit} remain available.')
				return render(request, 'marketplace/order_form.html', {
					'form': form,
					'listing': listing,
					'price_bounds': price_bounds,
				})

			order.listing = listing
			if owner_role == Profile.Role.FARMER:
				order.supplier = request.user
				order.farmer = listing.farmer
			else:
				# listing owner is a supplier; farmer (current user) responds to it
				order.supplier = listing.farmer
				order.farmer = request.user
			order.total_amount = order.quantity * order.offered_price
			order.status = Order.Status.PENDING
			order.save()
			OrderStatusLog.objects.create(order=order, status=order.status, note='Order placed', updated_by=request.user)
			messages.success(request, 'Order placed and sent for review.')
		return redirect('dashboard')
	return render(request, 'marketplace/order_form.html', {'form': form, 'listing': listing, 'price_bounds': price_bounds})


@login_required
def update_order_status(request, order_id):
	order = get_object_or_404(Order, pk=order_id)
	allowed = request.user.is_staff or request.user == order.farmer or request.user == order.supplier
	if not allowed:
		messages.error(request, 'You do not have permission to update this order.')
		return redirect('dashboard')

	allowed_statuses = get_allowed_order_statuses(order, request.user)
	# If the farmer is viewing a pending order, ensure they can confirm or cancel
	if request.user == order.farmer and order.status == Order.Status.PENDING:
		for opt in (Order.Status.CONFIRMED, Order.Status.CANCELLED):
			if opt not in allowed_statuses:
				allowed_statuses.append(opt)

	form = TrackingUpdateForm(request.POST or None, initial={'status': order.status}, allowed_statuses=allowed_statuses)
	if request.method == 'POST' and form.is_valid():
		new_status = form.cleaned_data['status']
		note = form.cleaned_data['note']
		counter_price = form.cleaned_data.get('counter_price')

		# Allow either party (farmer or supplier) to submit a counteroffer without changing status
		if counter_price and request.user in (order.farmer, order.supplier):
			try:
				cp = Decimal(counter_price)
				if cp > 0:
					order.offered_price = cp
					order.total_amount = order.quantity * order.offered_price
					if note:
						order.tracking_note = note
					order.save()
					OrderStatusLog.objects.create(order=order, status=order.status, note=f'Counteroffer: {cp} by {request.user.username}', updated_by=request.user)
					messages.success(request, 'Counteroffer submitted.')
					return redirect('dashboard')
			except Exception:
				messages.error(request, 'Invalid counter price provided.')
				return redirect('dashboard')

		if new_status not in allowed_statuses:
			messages.error(request, 'That status change is not allowed for your role or the current order state.')
			return redirect('dashboard')

		with transaction.atomic():
			listing = CropListing.objects.select_for_update().get(pk=order.listing_id)
			was_stock_reserved = order.status in [Order.Status.CONFIRMED, Order.Status.IN_TRANSIT, Order.Status.DELIVERED, Order.Status.COMPLETED]
			will_reserve_stock = new_status in [Order.Status.CONFIRMED, Order.Status.IN_TRANSIT, Order.Status.DELIVERED, Order.Status.COMPLETED]

			if not was_stock_reserved and will_reserve_stock:
				if order.quantity > listing.quantity_available:
					messages.error(request, 'Not enough stock left to confirm this order.')
					return redirect('dashboard')
				listing.quantity_available -= order.quantity
				if listing.quantity_available <= 0:
					listing.quantity_available = Decimal('0.00')
					listing.is_active = False
				listing.save(update_fields=['quantity_available', 'is_active', 'updated_at'])
			elif was_stock_reserved and new_status in [Order.Status.DENIED, Order.Status.CANCELLED]:
				listing.quantity_available += order.quantity
				listing.is_active = True
				listing.save(update_fields=['quantity_available', 'is_active', 'updated_at'])

			order.status = new_status
			order.tracking_note = note
			order.save()
		OrderStatusLog.objects.create(order=order, status=new_status, note=note, updated_by=request.user)
		messages.success(request, 'Order tracking updated.')
		return redirect('dashboard')

	return render(request, 'marketplace/tracking_form.html', {'form': form, 'order': order, 'allowed_statuses': allowed_statuses})


@login_required
def submit_review(request, order_id):
	order = get_object_or_404(Order, pk=order_id)
	if request.user != order.supplier:
		messages.error(request, 'Only the supplier involved in this order can leave a review.')
		return redirect('dashboard')

	if order.status not in [Order.Status.CONFIRMED, Order.Status.IN_TRANSIT, Order.Status.DELIVERED, Order.Status.COMPLETED]:
		messages.error(request, 'Reviews can only be submitted after the order has been placed and accepted.')
		return redirect('dashboard')

	if request.method == 'POST':
		form = OrderReviewForm(request.POST)
		if form.is_valid():
			rating = int(form.cleaned_data['rating'])
			comment = form.cleaned_data['comment'].strip()
			reviewee = order.farmer
			OrderReview.objects.update_or_create(
				order=order,
				reviewer=request.user,
				defaults={'reviewee': reviewee, 'rating': rating, 'comment': comment},
			)
			messages.success(request, 'Review submitted successfully.')
			return redirect('dashboard')
	else:
		form = OrderReviewForm()

	return render(request, 'marketplace/review_form.html', {'form': form, 'order': order})


@login_required
def ai_assistant(request):
	form = RecommendationForm(request.POST or None)
	weather_form = WeatherAlertForm(request.POST or None)
	soil_form = SoilAnalysisForm(request.POST or None)
	crop_form = CropAdvisoryForm(request.POST or None)
	chat_form = ChatForm(request.POST or None, request.FILES or None)
	insight = None
	weather_alert = None
	soil_insight = None
	crop_guidance = None
	# Load or create a conversation for this user
	conversations = Conversation.objects.filter(owner=request.user).order_by('-updated_at')
	conversation = conversations[0] if conversations.exists() else Conversation.objects.create(owner=request.user, title='AI assistant')
	if request.method == 'POST' and 'district' in request.POST and soil_form.is_valid():
		district = soil_form.cleaned_data.get('district')
		season = soil_form.cleaned_data.get('season')
		coords = DISTRICT_COORDINATES.get(district)
		if coords:
			lat, lon = coords
			soil_insight = generate_soil_insight(lat, lon, district=district, season=season)
			formatted = district.replace('_', ' ').title() if district else 'selected district'
			messages.success(request, f'Soil insight generated for {formatted} in {season or "the selected season"}.')
		else:
			messages.error(request, 'Invalid district selected for soil insight.')
	elif request.method == 'POST' and 'crop' in request.POST and crop_form.is_valid():
		crop_guidance = generate_crop_guidance(crop_form.cleaned_data['crop'])
		messages.success(request, f'Crop BMP and disease guidance loaded for {crop_guidance.crop}.')
	elif request.method == 'POST' and 'city' in request.POST and weather_form.is_valid():
		weather_alert = generate_weather_alert(weather_form.cleaned_data['city'])
		messages.success(request, f'Weather alert generated for {weather_alert.city}.')
	elif request.method == 'POST' and 'message' in request.POST and chat_form.is_valid():
		# Handle farmer chat + optional image via Groq multimodal model
		msg = chat_form.cleaned_data['message']
		img = chat_form.cleaned_data.get('image')
		image_url = ''
		image_data = None
		if img:
			saved = default_storage.save(f'uploads/{img.name}', img)
			try:
				image_url = default_storage.url(saved)
			except Exception:
				image_url = saved
			img.seek(0)
			encoded = base64.b64encode(img.read()).decode('utf-8')
			image_data = f'data:{img.content_type};base64,{encoded}'

		# save user message with image preview URL if available
		ChatMessage.objects.create(
			conversation=conversation,
			sender=request.user,
			role=ChatMessage.Role.USER,
			content=msg,
			image_url=image_url or '',
		)

		# call AI with image data when provided
		chat_reply = generate_chat_response(msg, image_data=image_data, allow_fallback=False)

		# if image-enabled AI did not respond, retry without image data for text-only output
		if not chat_reply and image_data:
			chat_reply = generate_chat_response(msg, allow_fallback=False)

		# save assistant reply only if we have actual AI output
		if chat_reply:
			ChatMessage.objects.create(
				conversation=conversation,
				sender=None,
				role=ChatMessage.Role.ASSISTANT,
				content=chat_reply,
			)
			conversation.save()
			messages.success(request, 'Response generated by AI assistant.')
		else:
			messages.error(request, 'AI service is unavailable. Please try again later or remove the image and retry.')

		# reload chat history to render
		chat_messages = conversation.messages.all()
		return render(request, 'marketplace/ai_assistant.html', {
			'form': form,
			'weather_form': weather_form,
			'soil_form': soil_form,
			'crop_form': crop_form,
			'chat_form': ChatForm(),
			'insight': insight,
			'weather_alert': weather_alert,
			'soil_insight': soil_insight,
			'crop_guidance': crop_guidance,
			'conversation': conversation,
			'conversations': conversations,
			'chat_messages': chat_messages,
		})
	elif request.method == 'POST' and form.is_valid():
		data = form.cleaned_data
		insight = generate_yield_insight(data['crop_name'], data['region'], data['season'])
		YieldRecommendation.objects.create(
			farmer=request.user,
			crop_name=insight.crop_name,
			region=insight.region,
			season=insight.season,
			expected_yield=insight.expected_yield,
			risk_level=insight.risk_level,
			advice=insight.advice,
		)
		messages.success(request, 'AI recommendation generated.')
	# default render: include conversation and chat history
	chat_messages = conversation.messages.all()
	return render(request, 'marketplace/ai_assistant.html', {
		'form': form,
		'weather_form': weather_form,
		'soil_form': soil_form,
		'crop_form': crop_form,
		'chat_form': chat_form,
		'insight': insight,
		'weather_alert': weather_alert,
		'soil_insight': soil_insight,
		'crop_guidance': crop_guidance,
		'conversation': conversation,
		'conversations': conversations,
		'chat_messages': chat_messages,
	})


from .constants import DISTRICT_COORDINATES
# from .forms import SoilAnalysisForm
from .services import generate_soil_insight  


@login_required
def soil_insight_view(request):
    form = SoilAnalysisForm(request.POST or None)
    soil_insight = None

    if request.method == 'POST' and form.is_valid():
        district = form.cleaned_data['district']
        season = form.cleaned_data.get('season')
        coords = DISTRICT_COORDINATES.get(district)

        if coords:
            lat, lon = coords
            soil_insight = generate_soil_insight(lat, lon, district=district, season=season)
            
            formatted_district = district.replace('_', ' ').title()
            messages.success(request, f'Soil insight generated for {formatted_district} district in {season or "the selected season"}.')
        else:
            messages.error(request, 'Invalid district selected.')

    return render(
        request,
        'marketplace/soil_insight.html',
        {'form': form, 'soil_insight': soil_insight}
    )
@login_required
def crop_guidance_view(request):
	form = CropAdvisoryForm(request.POST or None)
	crop_guidance = None
	if request.method == 'POST' and form.is_valid():
		crop_guidance = generate_crop_guidance(form.cleaned_data['crop'])
		messages.success(request, f'Crop BMP and disease guidance loaded for {crop_guidance.crop}.')
	return render(request, 'marketplace/crop_guidance.html', {'form': form, 'crop_guidance': crop_guidance})
