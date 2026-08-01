from django.contrib import admin

from .models import (
    ChatMessage,
    Conversation,
    CropListing,
    Order,
    OrderStatusLog,
    Profile,
    YieldRecommendation,
)


class ChatMessageInline(admin.TabularInline):
    model = ChatMessage
    extra = 0
    readonly_fields = ('role', 'sender', 'content', 'image_url', 'created_at')
    fields = ('role', 'sender', 'content', 'image_url', 'created_at')
    can_delete = False
    show_change_link = True


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'full_name', 'farm_name', 'location', 'phone')
    search_fields = ('user__username', 'full_name', 'farm_name', 'location', 'phone')
    list_filter = ('role',)
    ordering = ('user__username',)


@admin.register(CropListing)
class CropListingAdmin(admin.ModelAdmin):
    list_display = (
        'title',
        'farmer',
        'crop_type',
        'location',
        'price_per_unit',
        'quantity_available',
        'unit',
        'harvest_date',
        'is_active',
        'created_at',
    )
    list_filter = ('crop_type', 'location', 'is_active', 'harvest_date')
    search_fields = ('title', 'crop_type', 'farmer__username', 'description')
    date_hierarchy = 'created_at'
    list_editable = ('is_active',)
    raw_id_fields = ('farmer',)
    ordering = ('-created_at',)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'listing',
        'supplier',
        'farmer',
        'status',
        'quantity',
        'offered_price',
        'total_amount',
        'requested_delivery_date',
        'created_at',
        'updated_at',
    )
    list_filter = ('status', 'created_at', 'updated_at')
    search_fields = (
        'listing__title',
        'supplier__username',
        'farmer__username',
        'tracking_note',
    )
    date_hierarchy = 'created_at'
    raw_id_fields = ('listing', 'supplier', 'farmer')
    ordering = ('-created_at',)


@admin.register(OrderStatusLog)
class OrderStatusLogAdmin(admin.ModelAdmin):
    list_display = ('order', 'status', 'updated_by', 'note', 'created_at')
    list_filter = ('status', 'updated_by', 'created_at')
    search_fields = ('order__listing__title', 'updated_by__username', 'note')
    date_hierarchy = 'created_at'
    raw_id_fields = ('order', 'updated_by')
    ordering = ('-created_at',)


@admin.register(YieldRecommendation)
class YieldRecommendationAdmin(admin.ModelAdmin):
    list_display = (
        'crop_name',
        'region',
        'season',
        'risk_level',
        'farmer',
        'expected_yield',
        'created_at',
    )
    list_filter = ('region', 'season', 'risk_level', 'created_at')
    search_fields = ('crop_name', 'region', 'season', 'farmer__username')
    date_hierarchy = 'created_at'
    raw_id_fields = ('farmer',)
    ordering = ('-created_at',)


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ('title', 'owner', 'updated_at', 'created_at')
    list_filter = ('owner', 'updated_at', 'created_at')
    search_fields = ('title', 'owner__username')
    date_hierarchy = 'updated_at'
    raw_id_fields = ('owner',)
    inlines = (ChatMessageInline,)
    ordering = ('-updated_at',)


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ('conversation', 'role', 'sender', 'created_at', 'short_content')
    list_filter = ('role', 'created_at')
    search_fields = ('conversation__title', 'sender__username', 'content')
    date_hierarchy = 'created_at'
    raw_id_fields = ('conversation', 'sender')
    ordering = ('-created_at',)

    def short_content(self, obj):
        return obj.content[:100]
    short_content.short_description = 'Content'
