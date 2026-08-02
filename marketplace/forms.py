from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
# from .constants import DISTRICT_CHOICES 
from .models import CropListing, Order, Profile, YieldRecommendation


class TailwindFormMixin:
    base_class = 'w-full rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-slate-900 focus:border-brand-500 focus:ring-2 focus:ring-brand-100 outline-none'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            existing = field.widget.attrs.get('class', '')
            field.widget.attrs['class'] = f'{self.base_class} {existing}'.strip()


class StyledAuthenticationForm(TailwindFormMixin, AuthenticationForm):
    pass


class SignupForm(TailwindFormMixin, UserCreationForm):
    email = forms.EmailField(required=True)
    full_name = forms.CharField(max_length=120, required=True)
    role = forms.ChoiceField(choices=[(Profile.Role.FARMER, 'Farmer'), (Profile.Role.SUPPLIER, 'Supplier')])
    phone = forms.CharField(max_length=20, required=False)
    location = forms.CharField(
        max_length=120,
        required=True,
        label='Profile location',
        help_text='Enter your city or district, for example Kathmandu or Chitwan.',
    )
    farm_name = forms.CharField(max_length=120, required=False)

    class Meta:
        model = User
        fields = ('username', 'email', 'full_name', 'role', 'phone', 'location', 'farm_name', 'password1', 'password2')

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        if commit:
            user.save()
            profile = user.profile
            profile.full_name = self.cleaned_data['full_name']
            profile.role = self.cleaned_data['role']
            profile.phone = self.cleaned_data.get('phone', '')
            profile.location = self.cleaned_data.get('location', '')
            profile.farm_name = self.cleaned_data.get('farm_name', '')
            profile.save()
        return user


class ListingForm(TailwindFormMixin, forms.ModelForm):
    def __init__(self, *args, price_bounds=None, **kwargs):
        self.price_bounds = price_bounds
        super().__init__(*args, **kwargs)
        if self.price_bounds is not None:
            low, high = self.price_bounds
            self.fields['price_per_unit'].help_text = (
                f'Groq recommended price range: NRs. {low:.2f} - {high:.2f}. '
                'Use this range as guidance when choosing your listing price.'
            )

    class Meta:
        model = CropListing
        fields = ['title', 'crop_type', 'quantity_available', 'unit', 'price_per_unit', 'location', 'harvest_date', 'description', 'photo_url']
        widgets = {
            'harvest_date': forms.DateInput(attrs={'type': 'date'}),
        }


class OrderForm(TailwindFormMixin, forms.ModelForm):
    def __init__(self, *args, listing=None, price_bounds=None, **kwargs):
        self.listing = listing
        self.price_bounds = price_bounds
        super().__init__(*args, **kwargs)
        if listing is not None:
            self.fields['quantity'].widget.attrs['max'] = str(listing.quantity_available)
            self.fields['quantity'].help_text = f'Available: {listing.quantity_available} {listing.unit}'
            self.fields['offered_price'].initial = listing.price_per_unit
            if self.price_bounds is not None:
                low, high = self.price_bounds
                self.fields['offered_price'].help_text = (
                    f'Acceptable bid range: NRs. {low:.2f} - {high:.2f} per {listing.unit}. '
                    'Your bid must stay within this range.'
                )
            else:
                self.fields['offered_price'].help_text = f'Farmer suggested price: {listing.price_per_unit} per {listing.unit}'

    class Meta:
        model = Order
        fields = ['quantity', 'offered_price', 'requested_delivery_date', 'tracking_note']
        widgets = {
            'requested_delivery_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def clean_quantity(self):
        quantity = self.cleaned_data.get('quantity')
        if self.listing is not None and quantity is not None and quantity > self.listing.quantity_available:
            raise ValidationError(f'Quantity cannot exceed {self.listing.quantity_available} {self.listing.unit}.')
        return quantity

    def clean_offered_price(self):
        price = self.cleaned_data.get('offered_price')
        if self.price_bounds is not None and price is not None:
            low, high = self.price_bounds
            if price < low or price > high:
                raise ValidationError(f'Bid must be between NRs. {low:.2f} and {high:.2f} per {self.listing.unit}.')
        return price


class TrackingUpdateForm(TailwindFormMixin, forms.Form):
    status = forms.ChoiceField(choices=[])
    note = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}), required=False)
    counter_price = forms.DecimalField(required=False, max_digits=10, decimal_places=2)

    def __init__(self, *args, allowed_statuses=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.allowed_statuses = allowed_statuses or []
        status_choices = [(value, label) for value, label in Order.Status.choices if value in self.allowed_statuses]
        self.fields['status'].choices = status_choices
        if self.allowed_statuses:
            self.fields['status'].initial = self.allowed_statuses[0]


class OrderReviewForm(TailwindFormMixin, forms.Form):
    rating = forms.ChoiceField(
        choices=[(str(i), str(i)) for i in range(1, 6)],
        label='Rating',
        widget=forms.Select(attrs={'class': 'w-full rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-slate-900'})
    )
    comment = forms.CharField(
        widget=forms.Textarea(attrs={'rows': 4, 'placeholder': 'Share how the farmer or supplier handled this order.'}),
        required=False,
        label='Review comment'
    )


class RecommendationForm(TailwindFormMixin, forms.ModelForm):
    class Meta:
        model = YieldRecommendation
        fields = ['crop_name', 'region', 'season']





class CropAdvisoryForm(TailwindFormMixin, forms.Form):
    crop = forms.CharField(max_length=120, help_text='Enter a crop name, for example: maize, rice, potato.')


class ChatForm(TailwindFormMixin, forms.Form):
    message = forms.CharField(widget=forms.Textarea(attrs={'rows':3}), help_text='Ask a question about your crop or soil.')
    image = forms.ImageField(required=False, help_text='Optional: upload a photo of the crop or symptom.')


class WeatherAlertForm(TailwindFormMixin, forms.Form):
    city = forms.CharField(max_length=120, help_text='Enter a city or district name, such as Kathmandu or Chitwan.')


# class SoilAnalysisForm(TailwindFormMixin, forms.Form):
#     latitude = forms.FloatField(min_value=26.0, max_value=31.0, help_text='Nepal latitude, for example 28.5737.')
#     longitude = forms.FloatField(min_value=80.0, max_value=89.0, help_text='Nepal longitude, for example 80.8068.')



class DistrictAdvisoryForm(TailwindFormMixin, forms.Form):
    DISTRICT_CHOICES = [
        ('', '-- Select District --'),
        ('achham', 'Achham'),
        ('arghakhanchi', 'Arghakhanchi'),
        ('baglung', 'Baglung'),
        ('baitadi', 'Baitadi'),
        ('bajhang', 'Bajhang'),
        ('bajura', 'Bajura'),
        ('banke', 'Banke'),
        ('bara', 'Bara'),
        ('bardiya', 'Bardiya'),
        ('bhaktapur', 'Bhaktapur'),
        ('bhojpur', 'Bhojpur'),
        ('chitwan', 'Chitwan'),
        ('dadeldhura', 'Dadeldhura'),
        ('dailekh', 'Dailekh'),
        ('dang', 'Dang'),
        ('darchula', 'Darchula'),
        ('dhading', 'Dhading'),
        ('dhankuta', 'Dhankuta'),
        ('dhanusha', 'Dhanusha'),
        ('dolakha', 'Dolakha'),
        ('dolpa', 'Dolpa'),
        ('doti', 'Doti'),
        ('eastern_rukum', 'Eastern Rukum'),
        ('gorkha', 'Gorkha'),
        ('gulmi', 'Gulmi'),
        ('humla', 'Humla'),
        ('ilam', 'Ilam'),
        ('jajarkot', 'Jajarkot'),
        ('jhapa', 'Jhapa'),
        ('jumla', 'Jumla'),
        ('kailali', 'Kailali'),
        ('kalikot', 'Kalikot'),
        ('kanchanpur', 'Kanchanpur'),
        ('kapilvastu', 'Kapilvastu'),
        ('kaski', 'Kaski'),
        ('kathmandu', 'Kathmandu'),
        ('kavrepalanchok', 'Kavrepalanchok'),
        ('khotang', 'Khotang'),
        ('lalitpur', 'Lalitpur'),
        ('lamjung', 'Lamjung'),
        ('mahottari', 'Mahottari'),
        ('makwanpur', 'Makwanpur'),
        ('manang', 'Manang'),
        ('morang', 'Morang'),
        ('mugu', 'Mugu'),
        ('mustang', 'Mustang'),
        ('myagdi', 'Myagdi'),
        ('nawalpur', 'Nawalpur (Nawalparasi East)'),
        ('nuwakot', 'Nuwakot'),
        ('okhaldhunga', 'Okhaldhunga'),
        ('palpa', 'Palpa'),
        ('panchthar', 'Panchthar'),
        ('parasi', 'Parasi (Nawalparasi West)'),
        ('parbat', 'Parbat'),
        ('parsa', 'Parsa'),
        ('pyuthan', 'Pyuthan'),
        ('ramechhap', 'Ramechhap'),
        ('rasuwa', 'Rasuwa'),
        ('rautahat', 'Rautahat'),
        ('rolpa', 'Rolpa'),
        ('rupandehi', 'Rupandehi'),
        ('salyan', 'Salyan'),
        ('sankhuwasabha', 'Sankhuwasabha'),
        ('saptari', 'Saptari'),
        ('sarlahi', 'Sarlahi'),
        ('sindhuli', 'Sindhuli'),
        ('sindhupalchok', 'Sindhupalchok'),
        ('siraha', 'Siraha'),
        ('solukhumbu', 'Solukhumbu'),
        ('sunsari', 'Sunsari'),
        ('surkhet', 'Surkhet'),
        ('syangja', 'Syangja'),
        ('tanahun', 'Tanahun'),
        ('taplejung', 'Taplejung'),
        ('terhathum', 'Terhathum'),
        ('udayapur', 'Udayapur'),
        ('western_rukum', 'Western Rukum'),
    ]

    district = forms.ChoiceField(
        choices=DISTRICT_CHOICES,
        widget=forms.Select(attrs={
            'class': 'block w-full rounded-lg border border-gray-300 bg-white px-4 py-2.5 text-sm text-gray-900 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20'
        }),
        help_text='Select your district to fetch NARC soil and crop advisory.'
    )



# class SoilAnalysisForm(TailwindFormMixin, forms.Form):
#     district = forms.ChoiceField(
#         choices=DISTRICT_CHOICES,
#         widget=forms.Select(attrs={
#             'class': 'block w-full rounded-lg border border-gray-300 bg-white px-4 py-2.5 text-sm text-gray-900 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20'
#         }),
#         help_text='Select a district in Nepal to fetch NARC soil data.'
#     )

from django import forms
from .constants import DISTRICT_CHOICES

class SoilAnalysisForm(TailwindFormMixin, forms.Form):
    SEASON_CHOICES = [
        ('', '-- Select Season --'),
        ('spring', 'Spring'),
        ('summer', 'Summer'),
        ('monsoon', 'Monsoon'),
        ('autumn', 'Autumn'),
        ('winter', 'Winter'),
    ]

    district = forms.ChoiceField(
        choices=DISTRICT_CHOICES,
        widget=forms.Select(attrs={
            'class': 'block w-full rounded-lg border border-gray-300 bg-white px-4 py-2.5 text-sm text-gray-900 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20'
        }),
        help_text='Select your district to fetch NARC soil and crop advisory.'
    )
    season = forms.ChoiceField(
        choices=SEASON_CHOICES,
        required=True,
        label='Season',
        widget=forms.Select(attrs={
            'class': 'block w-full rounded-lg border border-gray-300 bg-white px-4 py-2.5 text-sm text-gray-900 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20'
        }),
        help_text='Choose the season to get crop recommendations that match the planting window.'
    )