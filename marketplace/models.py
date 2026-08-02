from django.contrib.auth.models import User
from django.db import models


class Profile(models.Model):
	class Role(models.TextChoices):
		FARMER = 'farmer', 'Farmer'
		SUPPLIER = 'supplier', 'Supplier'
		ADMIN = 'admin', 'Admin'

	user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
	role = models.CharField(max_length=20, choices=Role.choices, default=Role.FARMER)
	full_name = models.CharField(max_length=120, blank=True)
	phone = models.CharField(max_length=20, blank=True)
	location = models.CharField(max_length=120, blank=True)
	farm_name = models.CharField(max_length=120, blank=True)
	avatar_url = models.URLField(blank=True)

	def __str__(self):
		return f'{self.user.username} ({self.role})'


class CropListing(models.Model):
	farmer = models.ForeignKey(User, on_delete=models.CASCADE, related_name='crop_listings')
	title = models.CharField(max_length=140)
	crop_type = models.CharField(max_length=80)
	quantity_available = models.DecimalField(max_digits=10, decimal_places=2)
	unit = models.CharField(max_length=30, default='kg')
	price_per_unit = models.DecimalField(max_digits=10, decimal_places=2)
	location = models.CharField(max_length=120)
	harvest_date = models.DateField()
	description = models.TextField(blank=True)
	photo_url = models.URLField(blank=True)
	is_active = models.BooleanField(default=True)
	created_at = models.DateTimeField(auto_now_add=True)
	updated_at = models.DateTimeField(auto_now=True)

	def __str__(self):
		return f'{self.title} - {self.farmer.username}'


class Order(models.Model):
	class Status(models.TextChoices):
		PENDING = 'pending', 'Pending farmer review'
		CONFIRMED = 'confirmed', 'Confirmed'
		DENIED = 'denied', 'Denied'
		IN_TRANSIT = 'in_transit', 'In transit'
		DELIVERED = 'delivered', 'Delivered'
		COMPLETED = 'completed', 'Completed'
		CANCELLED = 'cancelled', 'Cancelled'

	listing = models.ForeignKey(CropListing, on_delete=models.CASCADE, related_name='orders')
	supplier = models.ForeignKey(User, on_delete=models.CASCADE, related_name='supplier_orders')
	farmer = models.ForeignKey(User, on_delete=models.CASCADE, related_name='farmer_orders')
	quantity = models.DecimalField(max_digits=10, decimal_places=2)
	offered_price = models.DecimalField(max_digits=10, decimal_places=2)
	total_amount = models.DecimalField(max_digits=12, decimal_places=2)
	status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
	tracking_note = models.CharField(max_length=255, blank=True)
	requested_delivery_date = models.DateField(null=True, blank=True)
	created_at = models.DateTimeField(auto_now_add=True)
	updated_at = models.DateTimeField(auto_now=True)
    

	def __str__(self):
		return f'Order #{self.pk or "new"} - {self.listing.title}'


class OrderStatusLog(models.Model):
	order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='status_logs')
	status = models.CharField(max_length=20, choices=Order.Status.choices)
	note = models.CharField(max_length=255, blank=True)
	updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='status_updates')
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ['created_at']


class OrderReview(models.Model):
	class Rating(models.IntegerChoices):
		ONE = 1, '1 star'
		TWO = 2, '2 stars'
		THREE = 3, '3 stars'
		FOUR = 4, '4 stars'
		FIVE = 5, '5 stars'

	order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='reviews')
	reviewer = models.ForeignKey(User, on_delete=models.CASCADE, related_name='reviews_written')
	reviewee = models.ForeignKey(User, on_delete=models.CASCADE, related_name='reviews_received')
	rating = models.PositiveSmallIntegerField(choices=Rating.choices)
	comment = models.TextField(blank=True)
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ['-created_at']
		constraints = [
			models.UniqueConstraint(fields=['order', 'reviewer'], name='unique_order_reviewer_review')
		]

	def __str__(self):
		return f'{self.reviewer.username} -> {self.reviewee.username} ({self.rating} stars)'


class YieldRecommendation(models.Model):
	farmer = models.ForeignKey(User, on_delete=models.CASCADE, related_name='yield_recommendations')
	crop_name = models.CharField(max_length=80)
	region = models.CharField(max_length=120)
	season = models.CharField(max_length=40)
	expected_yield = models.CharField(max_length=80)
	risk_level = models.CharField(max_length=40)
	advice = models.TextField()
	created_at = models.DateTimeField(auto_now_add=True)

	def __str__(self):
		return f'{self.crop_name} - {self.region}'


class Conversation(models.Model):
	owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='conversations')
	title = models.CharField(max_length=200, blank=True)
	created_at = models.DateTimeField(auto_now_add=True)
	updated_at = models.DateTimeField(auto_now=True)

	def __str__(self):
		return self.title or f'Conversation {self.pk} ({self.owner.username})'


class ChatMessage(models.Model):
	class Role(models.TextChoices):
		USER = 'user', 'User'
		ASSISTANT = 'assistant', 'Assistant'
		SYSTEM = 'system', 'System'

	conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name='messages')
	sender = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='chat_messages')
	role = models.CharField(max_length=20, choices=Role.choices, default=Role.USER)
	content = models.TextField()
	image_url = models.URLField(blank=True)
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ['created_at']

	def __str__(self):
		return f'{self.role}: {self.content[:120]}'



