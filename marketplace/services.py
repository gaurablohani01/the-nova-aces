from dataclasses import dataclass
import ast
import json
from decimal import Decimal
from json import JSONDecodeError
import re
from urllib.parse import urlencode
from urllib.request import urlopen

from django.conf import settings

from .models import Order


ORDER_STATUS_FLOW = {
    Order.Status.PENDING: {
        'farmer': [Order.Status.CONFIRMED, Order.Status.DENIED, Order.Status.CANCELLED],
        'staff': [Order.Status.CANCELLED],
    },
    Order.Status.CONFIRMED: {
        'supplier': [Order.Status.IN_TRANSIT],
        'staff': [Order.Status.CANCELLED],
    },
    Order.Status.IN_TRANSIT: {
        'supplier': [Order.Status.DELIVERED],
        'staff': [Order.Status.CANCELLED],
    },
    Order.Status.DELIVERED: {
        'staff': [Order.Status.COMPLETED],
        'supplier': [],
        'farmer': [],
    },
    Order.Status.DENIED: {
        'staff': [Order.Status.CANCELLED],
    },
    Order.Status.COMPLETED: {
        'staff': [],
    },
    Order.Status.CANCELLED: {
        'staff': [],
    },
}


@dataclass
class YieldInsight:
    crop_name: str
    region: str
    season: str
    expected_yield: str
    risk_level: str
    advice: str
    market_assurance: str
    source: str


@dataclass
class WeatherAlert:
    city: str
    temperature_c: str
    description: str
    severity: str
    advice: str
    wind_speed: str
    source: str


def _weather_advice(temp: float, description: str, wind_speed: float) -> tuple[str, str]:
    severity = 'Low'
    desc = description.lower() if description else ''
    if temp >= 35 or 'storm' in desc or wind_speed >= 12:
        severity = 'High'
    elif temp >= 30 or wind_speed >= 7 or any(term in desc for term in ('rain', 'shower', 'drizzle', 'wind', 'snow')):
        severity = 'Medium'

    if severity == 'High':
        advice = (
            'High risk weather: delay spraying, secure harvested crops, avoid field work during strong wind or heat, '
            'and protect stored produce from moisture.'
        )
    elif severity == 'Medium':
        advice = (
            'Moderate risk: monitor local forecasts, spray or irrigate during cooler hours, and keep harvest plans flexible '
            'if rain or wind arrives.'
        )
    else:
        advice = (
            'Low risk: proceed with normal farm activities, but continue to monitor the weather for any sudden changes.'
        )

    return severity, advice


def _fallback_weather_alert(city: str) -> WeatherAlert:
    severity, advice = _weather_advice(0.0, 'Unknown', 0.0)
    return WeatherAlert(
        city=city.title(),
        temperature_c='--',
        description='Weather data unavailable.',
        severity=severity,
        advice=advice,
        wind_speed='--',
        source='local fallback',
    )


@dataclass
class SoilInsight:
    latitude: str
    longitude: str
    elevation: str
    ph: str
    organic_matter: str
    total_nitrogen: str
    potassium: str
    p2o5: str
    boron: str
    zinc: str
    sand: str
    clay: str
    slit: str
    parentsoil: str
    province: str
    district: str
    palika: str
    fertilizer: dict
    recommendation: str
    recommended_crops: str
    season: str
    source: str


@dataclass
class CropStep:
    title: str
    crop: str
    stepone: str
    pictureone: str
    descriptionone: str
    steptwo: str | None = None
    picturetwo: str | None = None
    descriptiontwo: str | None = None
    stepthree: str | None = None
    picturethree: str | None = None
    descriptionthree: str | None = None
    stepfour: str | None = None
    picturefour: str | None = None
    descriptionfour: str | None = None
    stepfive: str | None = None
    picturefive: str | None = None
    descriptionfive: str | None = None
    stepsix: str | None = None
    picturesix: str | None = None
    descriptionsix: str | None = None
    stepseven: str | None = None
    pictureseven: str | None = None
    descriptionseven: str | None = None


@dataclass
class CropDisease:
    name: str
    description: str
    picture: str
    solution: str


@dataclass
class CropGuidance:
    crop: str
    bmp_sections: list[CropStep]
    diseases: list[CropDisease]
    source: str


def generate_yield_insight(crop_name: str, region: str, season: str) -> YieldInsight:
    # Use Groq chat to generate a structured JSON yield insight.
    prompt = (
        'You are an expert agricultural assistant. Return only valid JSON with these keys: '
        'crop_name, region, season, expected_yield, risk_level, advice, market_assurance. '
        'Keep values concise and practical for smallholder farmers in Nepal. '
        f'Inputs: crop={crop_name}; region={region}; season={season}.'
        'Expected_yield should be a short estimate like "18-24 tons/acre". '
        'Risk_level must be one of Low, Medium, or High.'
    )

    try:
        raw = generate_chat_response(prompt)
        parsed = None
        try:
            parsed = _extract_json_object(raw)
        except Exception:
            # Attempt to parse the raw string if it's already JSON
            try:
                parsed = json.loads(raw)
            except Exception:
                parsed = None

        if parsed:
            return YieldInsight(
                crop_name=str(parsed.get('crop_name', crop_name)).title(),
                region=str(parsed.get('region', region)).title(),
                season=str(parsed.get('season', season)).title(),
                expected_yield=str(parsed.get('expected_yield', 'Unknown')),
                risk_level=str(parsed.get('risk_level', 'Medium')).title(),
                advice=str(parsed.get('advice', 'Follow local best practices and consult an agronomist.')),
                market_assurance=str(parsed.get('market_assurance', 'Monitor local demand and prices.')),
                source='Groq',
            )
    except Exception:
        pass

    # If Groq failed or returned invalid JSON, provide a minimal fallback indicating the AI was used but output unavailable.
    return YieldInsight(
        crop_name=crop_name.title(),
        region=region.title(),
        season=season.title(),
        expected_yield='Unknown',
        risk_level='Medium',
        advice='AI service did not return a structured recommendation. Try again or upload more context.',
        market_assurance='Unavailable',
        source='Groq fallback',
    )




def _generate_gemini_yield_insight(crop_name: str, region: str, season: str) -> YieldInsight | None:
    api_key = getattr(settings, 'GEMINI_API_KEY', '')
    if not api_key:
        return None

    model = getattr(settings, 'GEMINI_MODEL', 'gemini-1.5-flash')
    url = f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}'
    prompt = (
        'You are an agricultural AI assistant for a micro-futures marketplace. '
        'Return only valid JSON with these keys: crop_name, region, season, expected_yield, risk_level, advice, market_assurance. '
        'Keep the advice practical, concise, and specific to the local region and season. '
        'Use these fields as input: '
        f'crop={crop_name}; region={region}; season={season}. '
        'Expected yield should be a short estimate such as "18-24 tons/acre". '
        'Risk level must be one of Low, Medium, or High. '
        'Market assurance should give a short pricing or demand note for the farmer and buyer.'
    )
    body = json.dumps({
        'contents': [{
            'role': 'user',
            'parts': [{'text': prompt}],
        }],
        'generationConfig': {
            'temperature': 0.4,
            'maxOutputTokens': 512,
            'responseMimeType': 'application/json',
        },
    })

    try:
        request = __import__('urllib.request').request.Request(
            url,
            data=body.encode('utf-8'),
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        with urlopen(request, timeout=12) as response:
            payload = response.read().decode('utf-8')
        data = json.loads(payload)
        text = data['candidates'][0]['content']['parts'][0]['text']
        parsed = _extract_json_object(text)
        return YieldInsight(
            crop_name=str(parsed.get('crop_name', crop_name)).title(),
            region=str(parsed.get('region', region)).title(),
            season=str(parsed.get('season', season)).title(),
            expected_yield=str(parsed.get('expected_yield', '8-14 tons/acre')),
            risk_level=str(parsed.get('risk_level', 'Medium')).title(),
            advice=str(parsed.get('advice', 'Use locally adapted agronomy practices and monitor the crop closely.')),
            market_assurance=str(parsed.get('market_assurance', 'Track buyer demand and negotiate a fair forward price.')),
            source=f'Gemini {model}',
        )
    except (OSError, KeyError, TypeError, ValueError, JSONDecodeError, IndexError):
        return None


def _extract_json_object(text: str) -> dict:
    cleaned = text.strip()
    if cleaned.startswith('```'):
        cleaned = re.sub(r'^```(?:json)?\s*', '', cleaned)
        cleaned = re.sub(r'\s*```$', '', cleaned)
    start = cleaned.find('{')
    end = cleaned.rfind('}')
    if start == -1 or end == -1 or end <= start:
        raise JSONDecodeError('No JSON object found', cleaned, 0)
    return json.loads(cleaned[start:end + 1])


def _normalize_text_value(value) -> str:
    if value is None:
        return ''
    if isinstance(value, (list, tuple, set)):
        return ', '.join(str(item).strip() for item in value if item is not None and str(item).strip())
    if isinstance(value, dict):
        items = []
        for k, v in value.items():
            item = str(v).strip()
            if item:
                items.append(item)
        return ', '.join(items)

    text = str(value).strip()
    if not text:
        return ''

    if text.startswith('[') and text.endswith(']'):
        parsed = None
        try:
            parsed = json.loads(text)
        except Exception:
            try:
                parsed = ast.literal_eval(text)
            except Exception:
                parsed = None
        if isinstance(parsed, (list, tuple, set)):
            return ', '.join(str(item).strip() for item in parsed if item is not None and str(item).strip())

    if '\n' in text or '\r' in text:
        lines = [re.sub(r'^[\-•◦\s]+', '', line).strip() for line in re.split(r'[\r\n]+', text)]
        cleaned_lines = [line for line in lines if line]
        if len(cleaned_lines) > 1:
            return ', '.join(cleaned_lines)

    if ',' in text:
        parts = [part.strip(" '\"-•◦") for part in text.split(',') if part.strip(" '\"-•◦")]
        if len(parts) > 1:
            return ', '.join(parts)

    if ';' in text:
        parts = [part.strip(" '\"-•◦") for part in text.split(';') if part.strip(" '\"-•◦")]
        if len(parts) > 1:
            return ', '.join(parts)

    return text


def _has_valid_soil_data(soil: dict) -> bool:
    if not isinstance(soil, dict):
        return False

    invalid_tokens = {'', '--', 'na', 'n/a', 'null', 'none'}
    fields = [
        'ph', 'organic_matter', 'total_nitrogen', 'potassium', 'p2o5',
        'boron', 'zinc', 'sand', 'clay', 'slit',
    ]

    for key in fields:
        value = soil.get(key)
        if value is None:
            continue
        if isinstance(value, (int, float)):
            return True
        normalized = str(value).strip().lower()
        if normalized not in invalid_tokens:
            return True
    return False


def get_allowed_order_statuses(order: Order, user) -> list[str]:
    role = 'staff' if user.is_staff else getattr(getattr(user, 'profile', None), 'role', None)
    return ORDER_STATUS_FLOW.get(order.status, {}).get(role, [])


def _normalize_price_value(value) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        try:
            return value.quantize(Decimal('0.01'))
        except Exception:
            return None
    if isinstance(value, (int, float)):
        try:
            return Decimal(str(value)).quantize(Decimal('0.01'))
        except Exception:
            return None

    text = str(value).strip().replace(',', '')
    if not text:
        return None
    cleaned = re.sub(r'[^0-9\.\-]', '', text)
    if not cleaned or cleaned in {'-', '.', '-.'}:
        return None
    try:
        return Decimal(cleaned).quantize(Decimal('0.01'))
    except Exception:
        return None


def _fallback_ltp_price_bounds(current_price: Decimal) -> dict[str, Decimal]:
    if current_price <= 0:
        current_price = Decimal('1.00')
    ltp = current_price.quantize(Decimal('0.01'))
    min_bid = (current_price * Decimal('0.90')).quantize(Decimal('0.01'))
    max_bid = (current_price * Decimal('1.10')).quantize(Decimal('0.01'))
    if min_bid <= 0:
        min_bid = Decimal('0.01')
    if max_bid < min_bid:
        max_bid = min_bid
    return {'ltp': ltp, 'min_bid': min_bid, 'max_bid': max_bid}


def recommend_crop_ltp_details(title: str, current_price: Decimal | str | float, crop_type: str | None = None) -> dict[str, Decimal] | None:
    current_price_dec = _normalize_price_value(current_price)
    if current_price_dec is None:
        return None

    normalized_title = (title or '').strip()
    normalized_crop_type = (crop_type or '').strip()

    prompt = (
        'You are a Nepal wholesale agricultural market advisor. '
        'Given the crop listing title and crop type, recommend the latest traded price (LTP) in Nepalese Rupees per unit '
        'and a valid bid range around that LTP. Return only valid JSON with keys "ltp", "min_bid", and "max_bid". '
        'Use numeric values only: no currency symbols, no units, and no extra commentary. '
        f'Title: "{normalized_title}". Crop type: "{normalized_crop_type}". Current listing price: "{current_price_dec}". '
        'Ensure min_bid <= ltp <= max_bid, and the range is within about ±20% of the current listing price.'
    )
    try:
        raw = generate_chat_response(prompt)
        parsed = None
        try:
            parsed = _extract_json_object(raw)
        except Exception:
            try:
                parsed = json.loads(raw)
            except Exception:
                parsed = None

        if isinstance(parsed, dict):
            ltp = _normalize_price_value(parsed.get('ltp'))
            min_bid = _normalize_price_value(parsed.get('min_bid'))
            max_bid = _normalize_price_value(parsed.get('max_bid'))
            if ltp is not None and min_bid is not None and max_bid is not None and min_bid <= ltp <= max_bid:
                bounded_min = max(min_bid, (current_price_dec * Decimal('0.80')).quantize(Decimal('0.01')))
                bounded_max = min(max_bid, (current_price_dec * Decimal('1.20')).quantize(Decimal('0.01')))
                if bounded_max >= bounded_min:
                    return {'ltp': ltp, 'min_bid': bounded_min, 'max_bid': bounded_max}
    except Exception:
        pass

    return _fallback_ltp_price_bounds(current_price_dec)


def recommend_crop_ltp_range(title: str, current_price: Decimal | str | float, crop_type: str | None = None) -> tuple[Decimal, Decimal] | None:
    details = recommend_crop_ltp_details(title, current_price, crop_type)
    if details is None:
        return None
    return details['min_bid'], details['max_bid']


def _format_season_label(season: str | None) -> str:
    label = (season or '').strip().lower()
    if label in {'spring', 'summer', 'monsoon', 'autumn', 'winter'}:
        return label.title()
    return 'Seasonal'


def generate_weather_alert(city: str) -> WeatherAlert:
    query = city.strip()
    if not query:
        return WeatherAlert(
            city='Unknown',
            temperature_c='--',
            description='No location provided.',
            severity='Low',
            advice='Add a city to check weather risk for spraying, irrigation, and harvest planning.',
            wind_speed='--',
            source='local fallback',
        )

    api_key = getattr(settings, 'OPENWEATHER_API_KEY', '')
    # Prefer weather data from OpenWeather, then enrich it with AI advice when possible.
    try:
        if api_key:
            params = urlencode({'q': query, 'appid': api_key, 'units': 'metric'})
            url = f"{getattr(settings, 'OPENWEATHER_BASE_URL', 'https://api.openweathermap.org/data/2.5/weather')}?{params}"
            with urlopen(url, timeout=8) as response:
                payload = response.read().decode('utf-8')
                data = json.loads(payload)

            temp = float(data['main']['temp'])
            description = data['weather'][0]['description'].title()
            wind_speed = float(data.get('wind', {}).get('speed', 0.0))
            severity, advice = _weather_advice(temp, description, wind_speed)
            source = 'OpenWeather'

            try:
                ai_prompt = (
                    f'You are an agricultural assistant. Given weather data, return only a JSON object with keys severity (Low|Medium|High) and advice. '
                    f'Weather: city={data.get("name", query)}, temp={temp}C, description="{description}", wind_speed={wind_speed} m/s. '
                    'Advice should be actionable for smallholder farmers (spraying, irrigation, harvest safety) and concise.'
                )
                ai_resp = generate_chat_response(ai_prompt)
                ai_parsed = None
                try:
                    ai_parsed = _extract_json_object(ai_resp)
                except Exception:
                    try:
                        ai_parsed = json.loads(ai_resp)
                    except Exception:
                        ai_parsed = None

                if ai_parsed and isinstance(ai_parsed, dict):
                    severity = ai_parsed.get('severity') or severity
                    advice = ai_parsed.get('advice') or advice
                    source = 'Groq'
                else:
                    source = 'OpenWeather + local fallback'
            except Exception:
                source = 'OpenWeather + local fallback'

            return WeatherAlert(
                city=data.get('name') or query.title(),
                temperature_c=f'{temp:.1f}°C',
                description=description,
                severity=str(severity).title(),
                advice=str(advice),
                wind_speed=f'{wind_speed:.1f} m/s',
                source=source,
            )
    except (OSError, KeyError, TypeError, ValueError, JSONDecodeError):
        pass

    return _fallback_weather_alert(query)


def generate_soil_insight(latitude: float, longitude: float, district: str | None = None, season: str | None = None) -> SoilInsight:
    season_label = _format_season_label(season)
    # Load soil properties from the external NARC soil API, and use Groq only to generate a recommendation.
    api_base = getattr(settings, 'SOIL_API_BASE_URL', 'https://soil.narc.gov.np/soil/api/')
    params = urlencode({'lat': latitude, 'lon': longitude})
    url = f'{api_base}?{params}'

    try:
        with urlopen(url, timeout=12) as response:
            payload = response.read().decode('utf-8')
        data = json.loads(payload)
        if not data or (isinstance(data, list) and len(data) == 0):
            return _ai_fallback_soil_insight(latitude, longitude, district)

        soil = data[0] if isinstance(data, list) and data else data
        if not isinstance(soil, dict):
            return _ai_fallback_soil_insight(latitude, longitude, district)

        if not _has_valid_soil_data(soil):
            return _ai_fallback_soil_insight(latitude, longitude, district)

        fertilizer = soil.get('fertilizer', {}) if isinstance(soil.get('fertilizer', {}), dict) else {}
        coord = soil.get('coord', {}) if isinstance(soil.get('coord', {}), dict) else {}

        # Try to generate an AI-driven recommendation based on the soil API data only.
        ai_recommendation = None
        ai_source = None
        recommended_crops = ''
        try:
            ai_prompt = (
                'You are an expert agronomist for Nepal. Given the following soil analysis, return only a concise recommendation and a short list of recommended crops. '
                f'Focus on crops that are best suited for the {season_label.lower()} season in Nepal. '
                'Do not attempt to guess district or other soil values. '
                'Respond with a JSON object containing keys "recommendation" and "recommended_crops". '
                'Soil data: ' + json.dumps({
                    'ph': soil.get('ph'),
                    'organic_matter': soil.get('organic_matter'),
                    'total_nitrogen': soil.get('total_nitrogen'),
                    'potassium': soil.get('potassium'),
                    'p2o5': soil.get('p2o5'),
                    'boron': soil.get('boron'),
                    'zinc': soil.get('zinc'),
                    'sand': soil.get('sand'),
                    'clay': soil.get('clay'),
                    'slit': soil.get('slit'),
                })
            )
            ai_raw = generate_chat_response(ai_prompt, model='llama-3.3-13b')
            try:
                ai_parsed = _extract_json_object(ai_raw)
            except Exception:
                try:
                    ai_parsed = json.loads(ai_raw)
                except Exception:
                    ai_parsed = None

            if isinstance(ai_parsed, dict) and ai_parsed.get('recommendation'):
                ai_recommendation = str(ai_parsed.get('recommendation')).strip()
                recommended_crops = _normalize_text_value(ai_parsed.get('recommended_crops', ''))
                ai_source = 'Groq'
            elif isinstance(ai_raw, str) and ai_raw.strip():
                ai_recommendation = ai_raw.strip()
                recommended_crops = ''
                ai_source = 'Groq'
        except Exception:
            ai_recommendation = None
            ai_source = None

        local_recommendation = _soil_recommendation(soil, fertilizer)
        local_crops = _soil_recommended_crops(soil, season_label)
        local_fertilizer_guidance = _build_fertilizer_guidance(soil, fertilizer, season=season_label)

        if not ai_recommendation:
            recommendation = local_recommendation
            recommended_crops = local_crops
            source = 'Nepal Soil API'
        else:
            recommendation = ai_recommendation
            recommended_crops = recommended_crops or local_crops
            source = ai_source or 'Groq'

        fertilizer_guidance = local_fertilizer_guidance
        if ai_recommendation:
            try:
                guidance_prompt = (
                    'You are an expert agronomist for Nepal. Using the soil values and the NARC-style fertilizer table, '
                    'return only a short practical fertilizer guidance paragraph for farmers. '
                    f'Focus on the {season_label.lower()} season and the following soil data: {json.dumps({
                        'ph': soil.get('ph'),
                        'organic_matter': soil.get('organic_matter'),
                        'total_nitrogen': soil.get('total_nitrogen'),
                        'potassium': soil.get('potassium'),
                        'p2o5': soil.get('p2o5'),
                        'boron': soil.get('boron'),
                        'zinc': soil.get('zinc'),
                        'sand': soil.get('sand'),
                        'clay': soil.get('clay'),
                        'slit': soil.get('slit'),
                        'fertilizer': fertilizer,
                    })} '
                    'Keep it concise, practical, and suitable for farmers.'
                )
                guidance_raw = generate_chat_response(guidance_prompt, model='llama-3.3-13b')
                if guidance_raw and guidance_raw.strip():
                    fertilizer_guidance = guidance_raw.strip()
            except Exception:
                fertilizer_guidance = local_fertilizer_guidance

        return SoilInsight(
            latitude=str(coord.get('lat', latitude)),
            longitude=str(coord.get('lon', longitude)),
            elevation=str(coord.get('elevation', '--')),
            ph=str(soil.get('ph', '--')).strip(),
            organic_matter=str(soil.get('organic_matter', '--')).strip(),
            total_nitrogen=str(soil.get('total_nitrogen', '--')).strip(),
            potassium=str(soil.get('potassium', '--')).strip(),
            p2o5=str(soil.get('p2o5', '--')).strip(),
            boron=str(soil.get('boron', '--')).strip(),
            zinc=str(soil.get('zinc', '--')).strip(),
            sand=str(soil.get('sand', '--')).strip(),
            clay=str(soil.get('clay', '--')).strip(),
            slit=str(soil.get('slit', '--')).strip(),
            parentsoil=str(soil.get('parentsoil', '--')).strip(),
            province=str(soil.get('province', '--')).strip(),
            district=str(soil.get('district', '--')).strip(),
            palika=str(soil.get('palika', '--')).strip(),
            fertilizer={
                **fertilizer,
                'guidance': fertilizer_guidance,
            },
            recommendation=recommendation,
            recommended_crops=recommended_crops,
            season=season_label,
            source=source,
        )
    except (OSError, KeyError, TypeError, ValueError, JSONDecodeError, IndexError):
        return _ai_fallback_soil_insight(latitude, longitude, district)


def generate_crop_guidance(crop: str) -> CropGuidance:
    crop_slug = _normalize_crop_slug(crop)
    bmp_sections = _fetch_crop_bmp_sections(crop_slug)
    diseases = _fetch_crop_diseases(crop_slug)
    return CropGuidance(
        crop=crop_slug.title(),
        bmp_sections=bmp_sections,
        diseases=diseases,
        source='NARC BMP/TSM API',
    )


def _normalize_crop_slug(crop: str) -> str:
    return crop.strip().lower().replace(' ', '')


def _fetch_crop_bmp_sections(crop_slug: str) -> list[CropStep]:
    api_base = getattr(settings, 'NARC_API_BASE_URL', 'https://soil.narc.gov.np')
    url = f'{api_base}/crop/api/bmp/{crop_slug}'
    try:
        with urlopen(url, timeout=12) as response:
            data = json.loads(response.read().decode('utf-8'))
        if isinstance(data, dict):
            return [_dict_to_crop_step(title, section) for title, section in data.items()]
    except (OSError, KeyError, TypeError, ValueError, JSONDecodeError):
        pass
    return []


def _fetch_crop_diseases(crop_slug: str) -> list[CropDisease]:
    api_base = getattr(settings, 'NARC_API_BASE_URL', 'https://soil.narc.gov.np')
    url = f'{api_base}/crop/api/tsm/{crop_slug}'
    try:
        with urlopen(url, timeout=12) as response:
            data = json.loads(response.read().decode('utf-8'))
        if isinstance(data, dict):
            return [
                CropDisease(
                    name=str(item.get('Name', 'Unknown')),
                    description=str(item.get('Description', '')),
                    picture=str(item.get('Picture', '')),
                    solution=str(item.get('Solution', '')),
                )
                for item in data.values()
                if isinstance(item, dict)
            ]
    except (OSError, KeyError, TypeError, ValueError, JSONDecodeError):
            pass
    return []


def _dict_to_crop_step(title: str, section: dict) -> CropStep:
    return CropStep(
        title=title,
        crop=str(section.get('crop', title)),
        stepone=str(section.get('stepone', '')),
        pictureone=str(section.get('Pictureone', '')),
        descriptionone=str(section.get('descriptionone', '')),
        steptwo=str(section.get('steptwo', '')) if section.get('steptwo') else None,
        picturetwo=str(section.get('Picturetwo', '')) if section.get('Picturetwo') else None,
        descriptiontwo=str(section.get('descriptiontwo', '')) if section.get('descriptiontwo') else None,
        stepthree=str(section.get('stepthree', '')) if section.get('stepthree') else None,
        picturethree=str(section.get('Picturethree', '')) if section.get('Picturethree') else None,
        descriptionthree=str(section.get('descriptionthree', '')) if section.get('descriptionthree') else None,
        stepfour=str(section.get('stepfour', '')) if section.get('stepfour') else None,
        picturefour=str(section.get('Picturefour', '')) if section.get('Picturefour') else None,
        descriptionfour=str(section.get('descriptionfour', '')) if section.get('descriptionfour') else None,
        stepfive=str(section.get('stepfive', '')) if section.get('stepfive') else None,
        picturefive=str(section.get('Picturefive', '')) if section.get('Picturefive') else None,
        descriptionfive=str(section.get('descriptionfive', '')) if section.get('descriptionfive') else None,
        stepsix=str(section.get('stepsix', '')) if section.get('stepsix') else None,
        picturesix=str(section.get('Picturesix', '')) if section.get('Picturesix') else None,
        descriptionsix=str(section.get('descriptionsix', '')) if section.get('descriptionsix') else None,
        stepseven=str(section.get('stepseven', '')) if section.get('stepseven') else None,
        pictureseven=str(section.get('Pictureseven', '')) if section.get('Pictureseven') else None,
        descriptionseven=str(section.get('descriptionseven', '')) if section.get('descriptionseven') else None,
    )


def _build_fertilizer_guidance(soil: dict, fertilizer: dict, season: str | None = None) -> str:
    season_label = _format_season_label(season)
    if isinstance(fertilizer, dict) and fertilizer:
        crop_names = list(fertilizer.keys())[:3]
        crops_text = ', '.join(str(name).title() for name in crop_names)
        summary = (
            f'For {season_label.lower()} season, use the following NARC-informed fertilizer plan for {crops_text}: '
            'apply basal nutrients according to the soil test, maintain organic matter, and follow local recommendations for split applications.'
        )
    else:
        summary = (
            f'For {season_label.lower()} season, prioritize organic matter, balanced NPK use, and micronutrient correction based on the soil test.'
        )

    ph_text = str(soil.get('ph', '')).strip()
    ph_value = None
    try:
        ph_value = float(ph_text)
    except (TypeError, ValueError):
        pass

    if ph_value is not None and ph_value < 6.0:
        summary += ' Since the soil is acidic, use lime cautiously and avoid excess ammonium-heavy fertilizer.'
    elif ph_value is not None and ph_value > 7.5:
        summary += ' Since the soil is alkaline, pay close attention to zinc and boron management.'

    return summary


def _soil_recommendation(soil: dict, fertilizer: dict) -> str:
    ph_text = str(soil.get('ph', '')).strip()
    ph_value = None
    try:
        ph_value = float(ph_text)
    except (TypeError, ValueError):
        pass

    base = 'Use the fertilizer table below as a starting point for local crop planning and adjust after a soil test or agronomist review.'
    if ph_value is not None:
        if ph_value < 6.0:
            base = 'Soil is acidic. Prioritize lime-sensitive crops carefully, apply organic matter, and avoid overusing ammonium-heavy fertilizer.'
        elif ph_value > 7.5:
            base = 'Soil is alkaline. Focus on crops that tolerate higher pH and watch micronutrients like zinc and boron closely.'

    if soil.get('organic_matter'):
        base += ' Organic matter is the main lever for improving structure, moisture holding, and nutrient retention.'
    if fertilizer:
        base += ' Fertilizer rates shown by crop are location-specific and should be used for contract planning and input budgeting.'
    return base


def _fallback_soil_insight(latitude: float, longitude: float, season: str | None = None) -> SoilInsight:
    season_label = _format_season_label(season)
    return SoilInsight(
        latitude=f'{latitude:.4f}',
        longitude=f'{longitude:.4f}',
        elevation='--',
        ph='--',
        organic_matter='--',
        total_nitrogen='--',
        potassium='--',
        p2o5='--',
        boron='--',
        zinc='--',
        sand='--',
        clay='--',
        slit='--',
        parentsoil='No soil API response',
        province='--',
        district='--',
        palika='--',
        fertilizer={},
        recommendation='The soil API is unavailable right now. Try again with a different coordinate or check the API service.',
        recommended_crops='No crop recommendation available.',
        season=season_label,
        source='local fallback',
    )


def _ai_fallback_soil_insight(latitude: float, longitude: float, district: str | None = None, season: str | None = None) -> SoilInsight:
    season_label = _format_season_label(season)
    location = 'district ' + district.replace('_', ' ').title() if district else f'latitude {latitude}, longitude {longitude}'
    ai_prompt = (
        'You are an expert agronomist for Nepal. Soil data is unavailable for the following location: ' + location + '. '
        f'Based on local agroecology, suggest a concise, practical recommendation and a short list of recommended crops for smallholder farmers for the {season_label.lower()} season. '
        'Do not invent exact pH or nutrient numbers. Respond with a JSON object containing keys "recommendation" and "recommended_crops".'
    )
    recommendation = 'The soil API is unavailable and no AI recommendation could be generated. Try again later.'
    recommended_crops = 'No crop recommendation available.'
    source = 'Groq fallback'

    try:
        ai_raw = generate_chat_response(ai_prompt, model='llama-3.3-13b')
        ai_parsed = None
        try:
            ai_parsed = _extract_json_object(ai_raw)
        except Exception:
            try:
                ai_parsed = json.loads(ai_raw)
            except Exception:
                ai_parsed = None

        if isinstance(ai_parsed, dict) and ai_parsed.get('recommendation'):
            recommendation = str(ai_parsed.get('recommendation')).strip()
            recommended_crops = _normalize_text_value(ai_parsed.get('recommended_crops', '')) or recommended_crops
        elif isinstance(ai_raw, str) and ai_raw.strip():
            recommendation = ai_raw.strip()
        source = 'Groq fallback'
    except Exception:
        pass

    return SoilInsight(
        latitude=f'{latitude:.4f}',
        longitude=f'{longitude:.4f}',
        elevation='--',
        ph='--',
        organic_matter='--',
        total_nitrogen='--',
        potassium='--',
        p2o5='--',
        boron='--',
        zinc='--',
        sand='--',
        clay='--',
        slit='--',
        parentsoil='No soil API response',
        province='--',
        district=district.replace('_', ' ').title() if district else '--',
        palika='--',
        fertilizer={},
        recommendation=recommendation,
        recommended_crops=recommended_crops,
        season=season_label,
        source=source,
    )


def _soil_recommended_crops(soil: dict, season: str | None = None) -> str:
    season_label = _format_season_label(season)
    ph_text = str(soil.get('ph', '')).strip()
    ph_value = None
    try:
        ph_value = float(ph_text)
    except (TypeError, ValueError):
        pass

    if ph_value is not None:
        if ph_value < 6.0:
            return f'For {season_label.lower()} season, acidic soils generally favor rice, potatoes, maize, beans, and leafy vegetables when organic matter is improved.'
        if ph_value > 7.5:
            return f'For {season_label.lower()} season, alkaline-tolerant crops like barley, sesame, lentils, and mustard are better suited; use zinc/boron nutrition as needed.'

    return f'For {season_label.lower()} season, consider locally adapted cereals, pulses, and vegetables; use balanced fertilizer and organic matter to broaden crop options.'


def _clean_assistant_response(content: str) -> str:
    if not content:
        return ''
    cleaned = str(content).strip()
    lower = cleaned.lower()

    # Remove common system/assistant self-intro phrases.
    intro_patterns = [
        r'^\s*(?:i am|i\'m|as an?)\s+(?:expert\s+)?agricultural assistant[^.!?]*[.!?]\s*',
        r'^\s*(?:i am|i\'m|as an?)\s+(?:expert\s+)?agriculture advisor[^.!?]*[.!?]\s*',
        r'^\s*as an? assistant[^.!?]*[.!?]\s*',
    ]
    for pattern in intro_patterns:
        cleaned = re.sub(pattern, '', cleaned, count=1, flags=re.IGNORECASE).strip()
        lower = cleaned.lower()

    markers = [
        "here's a thinking process:",
        'thinking process:',
        'thought process:',
        'self-correction',
        'final output generation:',
        'final output:',
        'final answer:',
        'output:',
        'final check against constraints:',
        'final check:',
        'ready.✅',
        'ready. ✔',
    ]

    for marker in markers:
        idx = lower.rfind(marker)
        if idx != -1:
            cleaned = cleaned[idx + len(marker):].strip()
            lower = cleaned.lower()
            break

    # Remove analysis-like intro blocks if they still remain.
    if cleaned.lower().startswith('1.') or 'analyze user input' in cleaned.lower():
        paragraphs = [p.strip() for p in re.split(r'\n\s*\n', cleaned) if p.strip()]
        if paragraphs:
            for paragraph in reversed(paragraphs):
                if not paragraph.lower().startswith(('1.', 'analyze', 'constraints', 'task', 'final check')):
                    cleaned = paragraph
                    break

    separator_patterns = [r'\n\s*\*\*.*?\*\*', r'\n\s*\d+\.', r'\n\s*\[[^\]]+\]']
    for pattern in separator_patterns:
        match = re.search(pattern, cleaned)
        if match:
            cleaned = cleaned[:match.start()].strip()

    return cleaned.strip() if cleaned else str(content).strip()


def _is_greeting(message: str) -> bool:
    text = (message or '').strip().lower()
    if not text:
        return False
    greeting_starts = (
        'hi',
        'hello',
        'hey',
        'namaste',
        'greetings',
        'good morning',
        'good afternoon',
        'good evening',
    )
    return text.startswith(greeting_starts)


def generate_chat_response(message: str, image_data: str | None = None, model: str = 'llama-3.3-70b-versatile', allow_fallback: bool = True) -> str:
    """Generate a chat response using Groq. Supports text-only or image+text vision prompts."""
    if _is_greeting(message):
        return 'I am Krishi AI. How can I help you?'
    try:
        from .groq_client import GroqClient
    except Exception:
        GroqClient = None

    system_prompt = (
        'You are a Nepal agriculture advisor for smallholder farmers. '
        'Provide a direct practical answer, avoid analysis, reasoning, or explanation. '
        'If the user asks you to describe an image, describe the image directly and do not add agricultural role details unless asked. '
        'Do not mention prompt preparation, system instructions, or any meta commentary. '
        'If the user greets you, answer briefly and continue with practical farming guidance. '
        'Never output numbered lists, step-by-step analysis, planning text, or any role-introduction sentence.'
    )

    if image_data:
        # Use a vision-capable Groq model and multimodal message format.
        default_vision_model = 'qwen/qwen3.6-27b'
        messages = [
            {'role': 'system', 'content': system_prompt},
            {
                'role': 'user',
                'content': [
                    {'type': 'text', 'text': message},
                    {
                        'type': 'image_url',
                        'image_url': {
                            'url': image_data,
                        },
                    },
                ],
            },
        ]
        fallback_models = [model] if model.startswith('qwen/') else [default_vision_model]
    else:
        messages = [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': message},
        ]
        fallback_models = [model, 'llama-3.3-70b-versatile', 'llama-3.3-70b']

    if GroqClient:
        try:
            client = GroqClient()
            for attempt_model in fallback_models:
                try:
                    raw_response = client.chat(messages=messages, model=attempt_model)
                    cleaned = _clean_assistant_response(raw_response)
                    if cleaned:
                        return cleaned
                except Exception as exc:
                    error_text = str(exc).lower()
                    if 'model_not_found' in error_text or 'does not exist' in error_text:
                        continue
                    break
        except Exception:
            pass

    if allow_fallback:
        reply = "AI service is unavailable. Meanwhile, describe symptom specifics: color, spots, wilting, and soil wetness. "
        reply += "Provide soil pH, recent fertilizer use, and the plant stage if possible."
        return reply

    return ''