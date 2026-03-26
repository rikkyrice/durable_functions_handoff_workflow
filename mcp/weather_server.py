"""
FastMCP Streamable HTTP Server — Weather
Open-Meteo (https://open-meteo.com/) を使用。APIキー不要・無料。

ツール:
  - get_weather          : 地名＋日時 → 1時間ごとの天気 (実況または予報)
  - get_daily_forecast   : 地名＋日数 → 日別の天気予報 (最大16日)
  - get_hourly_forecast  : 地名＋開始日時＋時間数 → 時間ごとの天気予報
"""

import json
import os
from datetime import datetime, timezone

import httpx
from fastmcp import FastMCP

mcp = FastMCP(
    name="Weather MCP Server",
    instructions=(
        "地名と日時を渡すと、その場所・時刻の天気情報を返します。"
        "Open-Meteo API (無料・APIキー不要) を使用しています。"
        "キャンプ場の天気確認や現地の気象条件の把握に活用できます。"
    ),
)

NOMINATIM_GEO_URL = "https://nominatim.openstreetmap.org/search"
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# 国コード → タイムゾーン 簡易マッピング
_COUNTRY_TIMEZONE: dict[str, str] = {
    "jp": "Asia/Tokyo",
    "us": "America/New_York",
    "gb": "Europe/London",
    "de": "Europe/Berlin",
    "fr": "Europe/Paris",
    "au": "Australia/Sydney",
    "cn": "Asia/Shanghai",
    "kr": "Asia/Seoul",
    "in": "Asia/Kolkata",
    "th": "Asia/Bangkok",
}

# WMO weather interpretation codes → 日本語説明
WMO_CODE_MAP: dict[int, str] = {
    0: "快晴",
    1: "ほぼ晴れ",
    2: "一部雲あり",
    3: "曇り",
    45: "霧",
    48: "着氷性の霧",
    51: "霧雨（弱）",
    53: "霧雨（中）",
    55: "霧雨（強）",
    56: "着氷性の霧雨（弱）",
    57: "着氷性の霧雨（強）",
    61: "雨（弱）",
    63: "雨（中）",
    65: "雨（強）",
    66: "着氷性の雨（弱）",
    67: "着氷性の雨（強）",
    71: "雪（弱）",
    73: "雪（中）",
    75: "雪（強）",
    77: "霰（あられ）",
    80: "にわか雨（弱）",
    81: "にわか雨（中）",
    82: "にわか雨（強）",
    85: "にわか雪（弱）",
    86: "にわか雪（強）",
    95: "雷雨",
    96: "雷雨＋雹（弱）",
    99: "雷雨＋雹（強）",
}


async def _geocode(location: str) -> dict | None:
    """地名を緯度経度に変換する内部ヘルパー (Nominatim/OpenStreetMap 使用)。"""
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            NOMINATIM_GEO_URL,
            params={
                "q": location,
                "format": "jsonv2",
                "limit": 1,
                "accept-language": "ja",
                "addressdetails": 1,
            },
            headers={"User-Agent": "WeatherMCPServer/1.0 (camp-weather-tool)"},
        )
    if resp.status_code != 200 or not resp.json():
        return None
    r = resp.json()[0]
    address = r.get("address", {})
    country_code = address.get("country_code", "").lower()
    tz = _COUNTRY_TIMEZONE.get(country_code, "UTC")
    admin1 = (
        address.get("state")
        or address.get("province")
        or address.get("region")
    )
    return {
        "name": r.get("name") or r.get("display_name", "").split(",")[0].strip(),
        "country": address.get("country"),
        "admin1": admin1,
        "latitude": float(r["lat"]),
        "longitude": float(r["lon"]),
        "timezone": tz,
    }


def _wmo_label(code: int | None) -> str:
    if code is None:
        return "不明"
    return WMO_CODE_MAP.get(int(code), f"コード {code}")


# ────────────────────────────────────────────────────────────
# ツール定義
# ────────────────────────────────────────────────────────────


@mcp.tool()
async def get_weather(location: str, datetime_str: str) -> str:
    """
    指定した地名・日時の天気情報を返します。

    過去72時間〜未来16日の範囲で参照できます。
    範囲外の場合はエラーメッセージを返します。

    Args:
        location: 地名・施設名・住所。例: "ふもとっぱらキャンプ場", "富士山", "北海道帯広市"
        datetime_str: 日時文字列。ISO 8601 形式推奨。
                      例: "2025-08-15T10:00", "2025-08-15T10:00:00+09:00"
                      時間を省略した場合は当日0時として処理します。
    Returns:
        JSON 文字列。場所・日時・気温・降水量・天気コード・風速などを含みます。
    """
    geo = await _geocode(location)
    if not geo:
        return json.dumps({"error": f"地名 '{location}' が見つかりませんでした。"}, ensure_ascii=False)

    # datetime をパース
    try:
        dt = datetime.fromisoformat(datetime_str)
    except ValueError:
        return json.dumps({"error": f"日時フォーマットが不正です: {datetime_str}"}, ensure_ascii=False)

    # タイムゾーンがない場合は JST として扱い UTC に変換
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    target_date = dt.date().isoformat()        # YYYY-MM-DD
    target_hour = dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:00")

    params = {
        "latitude": geo["latitude"],
        "longitude": geo["longitude"],
        "hourly": ",".join([
            "temperature_2m",
            "apparent_temperature",
            "precipitation_probability",
            "precipitation",
            "weathercode",
            "windspeed_10m",
            "winddirection_10m",
            "relativehumidity_2m",
            "cloudcover",
            "visibility",
        ]),
        "start_date": target_date,
        "end_date": target_date,
        "timezone": "UTC",
        "timeformat": "iso8601",
    }

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(OPEN_METEO_FORECAST_URL, params=params)

    if resp.status_code != 200:
        return json.dumps(
            {"error": f"Open-Meteo API エラー: HTTP {resp.status_code}", "detail": resp.text},
            ensure_ascii=False,
        )

    data = resp.json()
    hourly = data.get("hourly", {})
    times: list[str] = hourly.get("time", [])

    # 最も近い時刻のインデックスを探す
    idx = None
    for i, t in enumerate(times):
        if t.startswith(target_hour[:13]):  # YYYY-MM-DDTHH
            idx = i
            break

    if idx is None:
        # 範囲外の場合は当日の全時間帯を返す
        hours = [
            {
                "time_utc": times[i],
                "temperature_c": hourly["temperature_2m"][i],
                "apparent_temperature_c": hourly["apparent_temperature"][i],
                "precipitation_mm": hourly["precipitation"][i],
                "precipitation_prob_pct": hourly["precipitation_probability"][i],
                "weather": _wmo_label(hourly["weathercode"][i]),
                "windspeed_kmh": hourly["windspeed_10m"][i],
                "humidity_pct": hourly["relativehumidity_2m"][i],
            }
            for i in range(len(times))
        ]
        result = {
            "location": geo,
            "requested_datetime": datetime_str,
            "note": "指定時刻が当日データに存在しないため、当日の全時間帯を返します。",
            "hourly": hours,
        }
        return json.dumps(result, ensure_ascii=False, indent=2)

    result = {
        "location": geo,
        "datetime_utc": times[idx],
        "temperature_c": hourly["temperature_2m"][idx],
        "apparent_temperature_c": hourly["apparent_temperature"][idx],
        "precipitation_mm": hourly["precipitation"][idx],
        "precipitation_prob_pct": hourly["precipitation_probability"][idx],
        "weather": _wmo_label(hourly["weathercode"][idx]),
        "weathercode": hourly["weathercode"][idx],
        "windspeed_kmh": hourly["windspeed_10m"][idx],
        "winddirection_deg": hourly["winddirection_10m"][idx],
        "humidity_pct": hourly["relativehumidity_2m"][idx],
        "cloudcover_pct": hourly["cloudcover"][idx],
        "visibility_m": hourly["visibility"][idx],
    }
    return json.dumps(result, ensure_ascii=False, indent=2)


@mcp.tool()
async def get_daily_forecast(location: str, days: int = 7) -> str:
    """
    指定した地名の日別天気予報を取得します (最大16日先まで)。

    キャンプ日程を決める際に向向き・雨の可能性などを事前確認するのに便利です。

    Args:
        location: 地名・施設名・住所。例: "長野県蓼科高原", "阿蘇くじゅう国立公園"
        days: 予報日数 (1〜16, デフォルト: 7)
    Returns:
        JSON 文字列。日ごとの最高気温・最低気温・降水量・天気・日の出/日の入り時刻を含みます。
    """
    geo = await _geocode(location)
    if not geo:
        return json.dumps({"error": f"地名 '{location}' が見つかりませんでした。"}, ensure_ascii=False)

    days = max(1, min(16, days))
    today = datetime.now(tz=timezone.utc).date().isoformat()

    params = {
        "latitude": geo["latitude"],
        "longitude": geo["longitude"],
        "daily": ",".join([
            "weathercode",
            "temperature_2m_max",
            "temperature_2m_min",
            "apparent_temperature_max",
            "apparent_temperature_min",
            "sunrise",
            "sunset",
            "precipitation_sum",
            "precipitation_probability_max",
            "windspeed_10m_max",
            "winddirection_10m_dominant",
        ]),
        "forecast_days": days,
        "timezone": geo["timezone"],
        "timeformat": "iso8601",
    }

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(OPEN_METEO_FORECAST_URL, params=params)

    if resp.status_code != 200:
        return json.dumps(
            {"error": f"Open-Meteo API エラー: HTTP {resp.status_code}", "detail": resp.text},
            ensure_ascii=False,
        )

    data = resp.json()
    daily = data.get("daily", {})
    dates: list[str] = daily.get("time", [])

    forecast = [
        {
            "date": dates[i],
            "weather": _wmo_label(daily["weathercode"][i]),
            "weathercode": daily["weathercode"][i],
            "temp_max_c": daily["temperature_2m_max"][i],
            "temp_min_c": daily["temperature_2m_min"][i],
            "apparent_temp_max_c": daily["apparent_temperature_max"][i],
            "apparent_temp_min_c": daily["apparent_temperature_min"][i],
            "sunrise": daily["sunrise"][i],
            "sunset": daily["sunset"][i],
            "precipitation_sum_mm": daily["precipitation_sum"][i],
            "precipitation_prob_max_pct": daily["precipitation_probability_max"][i],
            "windspeed_max_kmh": daily["windspeed_10m_max"][i],
            "winddirection_dominant_deg": daily["winddirection_10m_dominant"][i],
        }
        for i in range(len(dates))
    ]

    result = {
        "location": geo,
        "timezone": geo["timezone"],
        "forecast_days": days,
        "daily": forecast,
    }
    return json.dumps(result, ensure_ascii=False, indent=2)


@mcp.tool()
async def get_hourly_forecast(
    location: str,
    start_datetime: str,
    hours: int = 24,
) -> str:
    """
    指定した地名の時間ごと天気予報を取得します。

    キャンプ当日の時間帯別の雨・気温の変化を細かく把握したい場合に使います。

    Args:
        location: 地名・施設名・住所。例: "山梨県南都留郡", "白馬村"
        start_datetime: 開始日時。ISO 8601 形式。例: "2025-07-20T06:00"
        hours: 取得する時間数 (1〜72, デフォルト: 24)
    Returns:
        JSON 文字列。1時間ごとの気温・降水量・天気・風速・湿度を含みます。
    """
    geo = await _geocode(location)
    if not geo:
        return json.dumps({"error": f"地名 '{location}' が見つかりませんでした。"}, ensure_ascii=False)

    try:
        dt_start = datetime.fromisoformat(start_datetime)
    except ValueError:
        return json.dumps({"error": f"日時フォーマットが不正です: {start_datetime}"}, ensure_ascii=False)

    if dt_start.tzinfo is None:
        dt_start = dt_start.replace(tzinfo=timezone.utc)

    hours = max(1, min(72, hours))
    start_date = dt_start.date().isoformat()

    # 終了日は開始日から最大3日後
    from datetime import timedelta
    end_date = (dt_start.date() + timedelta(hours=hours)).isoformat()

    params = {
        "latitude": geo["latitude"],
        "longitude": geo["longitude"],
        "hourly": ",".join([
            "temperature_2m",
            "apparent_temperature",
            "precipitation_probability",
            "precipitation",
            "weathercode",
            "windspeed_10m",
            "winddirection_10m",
            "relativehumidity_2m",
            "cloudcover",
        ]),
        "start_date": start_date,
        "end_date": end_date,
        "timezone": "UTC",
        "timeformat": "iso8601",
    }

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(OPEN_METEO_FORECAST_URL, params=params)

    if resp.status_code != 200:
        return json.dumps(
            {"error": f"Open-Meteo API エラー: HTTP {resp.status_code}", "detail": resp.text},
            ensure_ascii=False,
        )

    data = resp.json()
    hourly = data.get("hourly", {})
    times: list[str] = hourly.get("time", [])

    # start_datetime 以降の hours 件を抽出
    target_prefix = dt_start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H")
    start_idx = 0
    for i, t in enumerate(times):
        if t >= target_prefix:
            start_idx = i
            break

    entries = []
    for i in range(start_idx, min(start_idx + hours, len(times))):
        entries.append(
            {
                "time_utc": times[i],
                "temperature_c": hourly["temperature_2m"][i],
                "apparent_temperature_c": hourly["apparent_temperature"][i],
                "precipitation_mm": hourly["precipitation"][i],
                "precipitation_prob_pct": hourly["precipitation_probability"][i],
                "weather": _wmo_label(hourly["weathercode"][i]),
                "weathercode": hourly["weathercode"][i],
                "windspeed_kmh": hourly["windspeed_10m"][i],
                "winddirection_deg": hourly["winddirection_10m"][i],
                "humidity_pct": hourly["relativehumidity_2m"][i],
                "cloudcover_pct": hourly["cloudcover"][i],
            }
        )

    result = {
        "location": geo,
        "start_datetime": start_datetime,
        "hours_requested": hours,
        "hourly": entries,
    }
    return json.dumps(result, ensure_ascii=False, indent=2)


# ────────────────────────────────────────────────────────────
# エントリポイント
# ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "3001"))
    mcp.run(transport="streamable-http", host="0.0.0.0", port=port)
