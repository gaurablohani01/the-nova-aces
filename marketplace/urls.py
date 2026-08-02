from django.contrib.auth import views as auth_views
from django.urls import path

from .forms import StyledAuthenticationForm
from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('signup/', views.signup_view, name='signup'),
    path('login/', auth_views.LoginView.as_view(template_name='marketplace/login.html', authentication_form=StyledAuthenticationForm), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('orders-listings/', views.orders_listings_view, name='orders_listings'),
    path('public-orders-reviews/', views.public_orders_reviews, name='public_orders_reviews'),
    path('listings/create/', views.create_listing, name='create_listing'),
    path('listings/<int:listing_id>/order/', views.place_order, name='place_order'),
    path('orders/<int:order_id>/update/', views.update_order_status, name='update_order_status'),
    path('orders/<int:order_id>/review/', views.submit_review, name='submit_review'),
    path('ai/', views.ai_assistant, name='ai_assistant'),
    path('soil/', views.soil_insight_view, name='soil_insight'),
    path('crop-guidance/', views.crop_guidance_view, name='crop_guidance'),
]