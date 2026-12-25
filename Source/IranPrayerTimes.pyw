"""Iran Prayer Times Application (اوقات شرعی).

A lightweight PySide6 GUI application for displaying Persian (Jalali) dates
and Islamic prayer times for cities in Iran.

Dependencies:
    - PySide6 (Qt for Python)
    - jdatetime (Jalali/Persian calendar support)

Installation:
    Install dependencies via pip:

        pip install PySide6 jdatetime

Required Files:
    The following files must be located in the same directory as this script
    for the application to function correctly:

    - geographic_coordinates_of_cities_in_iran.json
        JSON database containing geographic coordinates for Iranian cities.

    - prayer.ico
        Application icon displayed in the window title bar.

Usage:
    Run directly:

        python IranPrayerTimes.pyw
DLord
"""

import json
import math
import sys
from pathlib import Path

import jdatetime
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

SCRIPT_VERSION = "۱.۰.۱"
WINDOW_TITLE = f"اوقات شرعی ایران   {SCRIPT_VERSION}"

# Set Persian locale once at module load time
jdatetime.set_locale(jdatetime.FA_LOCALE)

# ASCII-to-Farsi digit translation table
_DIGIT_TRANSLATION = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


# ---------------------------------------------------------------------------
# Centralized configuration constants
# ---------------------------------------------------------------------------
class Config:
    """Centralized configuration for the application."""

    TIMEZONE = 3.5
    FAJR_ANGLE = 17.7
    MAGHRIB_ANGLE = 4.5
    ISHA_ANGLE = 14.0
    GEO_JSON_FILE = "geographic_coordinates_of_cities_in_iran.json"
    ICON_PATH = Path(__file__).parent / "prayer.ico"


# Data manager: loads geographic data once into memory (singleton).
class DataManager:
    """Load and cache the geographic coordinates JSON data."""

    _data: list[dict] | None = None

    @classmethod
    def _load(cls) -> list[dict]:
        """Load the JSON file once and cache it in memory."""
        if cls._data is not None:
            return cls._data

        json_path = Path(__file__).parent / Config.GEO_JSON_FILE
        with open(json_path, "r", encoding="utf-8-sig") as f:
            cls._data = json.load(f)
        return cls._data

    @classmethod
    def get_provinces(cls) -> list[str]:
        """Return the sorted list of province names."""
        return [entry["province"] for entry in cls._load()]

    @classmethod
    def get_cities(cls, province: str) -> tuple[list[str], list[dict]]:
        """Return (city_names, city_data) for a given province."""
        data = cls._load()
        for entry in data:
            if entry["province"] == province:
                cities = entry.get("cities", [])
                names = [city["name"] for city in cities]
                return names, cities
        return [], []


def get_persian_date() -> str:
    """Return today's date formatted in Persian/Jalali with Farsi digits."""
    date_str = jdatetime.date.today().strftime("%A، %d %B %Y")
    return date_str.translate(_DIGIT_TRANSLATION)


class PrayerTimesCalculator:
    """Calculate prayer times for a given location and date using solar geometry."""

    def __init__(
        self,
        latitude: float,
        longitude: float,
        timezone: float,
        fajr_angle: float = 17.7,
        maghrib_angle: float = 4.5,
        isha_angle: float = 14.0,
    ):
        """Initialize with location, timezone, and prayer angle parameters."""
        self.latitude = latitude
        self.longitude = longitude
        self.timezone = timezone

        self.fajr_angle = fajr_angle
        self.maghrib_angle = maghrib_angle
        self.isha_angle = isha_angle

        # Reference day-fraction (of 24 h) for each prayer:
        # [Imsak, Fajr, Sunrise, Zohr, Asr, Sunset, Maghrib, Isha, Midnight]
        self._base_day_fractions = [
            5.0 / 24.0,  # 0: Imsak
            5.0 / 24.0,  # 1: Fajr
            6.0 / 24.0,  # 2: Sunrise
            12.0 / 24.0,  # 3: Zohr
            13.0 / 24.0,  # 4: Asr
            18.0 / 24.0,  # 5: Sunset
            18.0 / 24.0,  # 6: Maghrib
            18.0 / 24.0,  # 7: Isha
            0.0,  # 8: Midnight
        ]

    @staticmethod
    def _wrap_360(angle: float) -> float:
        """Normalize angle to [0, 360) range."""
        floored = angle - (math.floor(angle / 360.0) * 360.0)
        return floored + 360.0 if floored < 0.0 else floored

    @staticmethod
    def _wrap_24(hours: float) -> float:
        """Normalize hours to [0, 24) range."""
        floored = hours - (math.floor(hours / 24.0) * 24.0)
        return floored + 24.0 if floored < 0.0 else floored

    def _d_sin(self, angle: float) -> float:
        """Compute sine of an angle in degrees."""
        return math.sin((angle * 3.141592653589793) / 180.0)

    def _calculate_solar_geometry(self, jd: float) -> tuple[float, float]:
        """Compute solar declination and equation of time from a Julian Date."""
        # Days since J2000.0 epoch
        d12 = jd - 2451545.0

        # Mean anomaly and longitude
        mean_anomaly = self._wrap_360((0.98560028 * d12) + 357.529)
        mean_longitude = self._wrap_360((0.98564736 * d12) + 280.459)

        # Ecliptic longitude corrected for orbital eccentricity
        ecliptic_longitude = self._wrap_360(
            (self._d_sin(mean_anomaly * 2.0) * 0.02)
            + (self._d_sin(mean_anomaly) * 1.915)
            + mean_longitude
        )

        # Solar declination
        obliquity = 23.439 - (d12 * 3.6e-7)
        sin_declination = self._d_sin(ecliptic_longitude) * self._d_sin(obliquity)
        declination = (
            math.asin(max(-1.0, min(1.0, sin_declination))) * 180.0 / 3.141592653589793
        )

        # Right ascension and equation of time
        atan_num = self._d_sin(ecliptic_longitude) * math.cos(
            (obliquity * 3.141592653589793) / 180.0
        )
        atan_den = math.cos((ecliptic_longitude * 3.141592653589793) / 180.0)
        right_ascension = math.atan2(atan_num, atan_den)
        ra_hours = ((right_ascension * 180.0) / 3.141592653589793) / 15.0
        equation_of_time = (mean_longitude / 15.0) - self._wrap_24(ra_hours)

        return declination, equation_of_time

    def _solve_hour_angle(
        self, angle: float, day_fraction: float, direction: str, jd_base: float
    ) -> float:
        """Solve the hour-angle equation for a specific solar altitude."""
        declination, equation_of_time = self._calculate_solar_geometry(
            jd_base + day_fraction
        )

        # Solar transit adjusted by the equation of time
        solar_transit = self._wrap_24(12.0 - equation_of_time)

        # Hour-angle calculation via the spherical cosine law
        num = -self._d_sin(angle) - (
            self._d_sin(self.latitude) * self._d_sin(declination)
        )
        den = math.cos((self.latitude * 3.141592653589793) / 180.0) * math.cos(
            (declination * 3.141592653589793) / 180.0
        )

        # Guard against division by zero at extreme latitudes
        if den == 0:
            return float("nan")

        # Clip to [-1, 1] to prevent acos domain errors
        ratio_clipped = max(-1.0, min(1.0, num / den))

        # Convert acos result to hours
        hour_angle = (
            (math.acos(ratio_clipped) * 180.0) / 3.141592653589793
        ) * 0.06666666666666667

        if direction == "ccw":
            hour_angle = -hour_angle

        return solar_transit + hour_angle

    def _adjust_high_latitudes(
        self,
        calculated_time: float,
        fallback_base: float,
        angle: float,
        twilight_duration: float,
        direction: str,
    ) -> float:
        """Clamp twilight events at extreme latitudes to prevent anomalies."""
        night_portion = (angle * 0.016666666666666666) * twilight_duration
        diff = self._wrap_24(
            fallback_base - calculated_time
            if direction == "ccw"
            else calculated_time - fallback_base
        )
        if not math.isnan(calculated_time) and diff <= night_portion:
            return calculated_time
        return fallback_base + (-night_portion if direction == "ccw" else night_portion)

    def calculate_times(self, target_date: jdatetime.date) -> list[float]:
        """Calculate prayer times (as decimal hours) for a given date."""
        # Convert Jalali date to Gregorian components for the JD formula
        _gregorian = target_date.togregorian()
        year, month, day = _gregorian.year, _gregorian.month, _gregorian.day

        # Compute Julian Date
        if month <= 2:
            year -= 1
            month += 12

        century_floor = math.floor(year / 100.0)
        jd_base = (
            (
                (
                    (
                        math.floor((month + 1) * 30.6001)
                        + math.floor((year + 4716) * 365.25)
                    )
                    + day
                )
                + (math.floor(century_floor / 4.0) + (2.0 - century_floor))
            )
            - 1524.5
        ) - (self.longitude / 360.0)

        # Compute raw solar event times
        imsak = self._solve_hour_angle(
            10.0, self._base_day_fractions[0], "ccw", jd_base
        )
        fajr = self._solve_hour_angle(
            self.fajr_angle, self._base_day_fractions[1], "ccw", jd_base
        )
        sunrise = self._solve_hour_angle(
            0.833, self._base_day_fractions[2], "ccw", jd_base
        )

        # Zohr = solar noon corrected by equation of time
        zohr = self._wrap_24(
            12.0
            - self._calculate_solar_geometry(jd_base + self._base_day_fractions[3])[1]
        )

        # Asr altitude and time
        decl_asr, _ = self._calculate_solar_geometry(
            jd_base + self._base_day_fractions[4]
        )
        asr_altitude = (
            math.atan(
                1.0
                / (
                    math.tan(
                        (abs(self.latitude - decl_asr) * 3.141592653589793) / 180.0
                    )
                    + 1.0
                )
            )
            * 180.0
            / 3.141592653589793
        )
        asr = self._solve_hour_angle(
            -asr_altitude, self._base_day_fractions[4], None, jd_base
        )

        sunset = self._solve_hour_angle(
            0.833, self._base_day_fractions[5], None, jd_base
        )
        maghrib = self._solve_hour_angle(
            self.maghrib_angle, self._base_day_fractions[6], None, jd_base
        )
        isha = self._solve_hour_angle(
            self.isha_angle, self._base_day_fractions[7], None, jd_base
        )

        # Apply timezone offset
        raw_timeline = [imsak, fajr, sunrise, zohr, asr, sunset, maghrib, isha, 0.0]
        timezone_offset = self.timezone - (self.longitude / 15.0)
        for idx in range(9):
            raw_timeline[idx] = timezone_offset + raw_timeline[idx]

        # High-latitude correction
        twilight_duration = self._wrap_24(raw_timeline[2] - raw_timeline[5])
        raw_timeline[0] = self._adjust_high_latitudes(
            raw_timeline[0], raw_timeline[2], 10.0, twilight_duration, "ccw"
        )
        raw_timeline[1] = self._adjust_high_latitudes(
            raw_timeline[1], raw_timeline[2], self.fajr_angle, twilight_duration, "ccw"
        )
        raw_timeline[7] = self._adjust_high_latitudes(
            raw_timeline[7], raw_timeline[5], self.isha_angle, twilight_duration, None
        )
        raw_timeline[6] = self._adjust_high_latitudes(
            raw_timeline[6],
            raw_timeline[5],
            self.maghrib_angle,
            twilight_duration,
            None,
        )

        # Midnight = midpoint between sunset and next Fajr
        midnight_span = self._wrap_24(raw_timeline[1] - raw_timeline[5])
        raw_timeline[8] = self._wrap_24((midnight_span / 2.0) + raw_timeline[5])

        return raw_timeline[1:]

    @classmethod
    def format_time_string(cls, decimal_hours: float) -> str:
        """Convert decimal hours to 'HH:MM' string with half-minute rounding."""
        adjusted_hours = cls._wrap_24(decimal_hours + 0.008333333333333333)
        hours = math.floor(adjusted_hours)
        minutes = math.floor((adjusted_hours - hours) * 60.0)
        return f"{int(hours):02d}:{int(minutes):02d}"


class LargeCityComboBox(QComboBox):
    """A QComboBox subclass that ensures the popup has sufficient height."""

    def popup(self):
        """Override to set minimum height on the popup view."""
        p = super().popup()
        p.setMinimumHeight(200)
        p.setMinimumWidth(160)
        return p


class LinkLabel(QLabel):
    """A QLabel subclass that opens a URL when clicked."""

    def __init__(self, text: str, url: str, parent=None):
        """Initialize with display text and target URL."""
        super().__init__(text, parent)
        self.url = url
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event):
        """Override to open the URL when the label is clicked."""
        QDesktopServices.openUrl(QUrl(self.url))
        super().mousePressEvent(event)


class MainWindow(QMainWindow):
    """Main window for the Iran Prayer Times app with RTL Persian UI."""

    def __init__(self):
        """Initialize the main window with widgets and layouts."""
        super().__init__()
        self.setWindowTitle(WINDOW_TITLE)
        self.resize(280, 280)

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(8)

        horizontal_layout = QHBoxLayout()
        horizontal_layout.setAlignment(Qt.AlignHCenter)
        horizontal_layout.setSpacing(16)

        city_label = QLabel("شهر")
        city_label.setFont(QFont("Segoe UI", 11))

        self.city_combo = LargeCityComboBox()
        self.city_combo.setFont(QFont("Segoe UI", 11))
        self.city_combo.setLayoutDirection(Qt.RightToLeft)
        self.city_combo.setMinimumWidth(160)
        self.city_combo.setEnabled(False)
        self.city_combo.currentTextChanged.connect(self.on_city_changed)

        # استان (Province) section
        province_label = QLabel("استان")
        province_label.setFont(QFont("Segoe UI", 11))

        self.province_combo = QComboBox()
        self.province_combo.setFont(QFont("Segoe UI", 11))
        self.province_combo.setLayoutDirection(Qt.RightToLeft)
        self.province_combo.currentTextChanged.connect(
            lambda text: self.update_cities(text)
        )

        # Location selection info
        self.selection_info = QLabel()
        self.selection_info.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.selection_info.setAlignment(Qt.AlignCenter)

        # Persian date display
        self.date_label = QLabel()
        self.date_label.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.date_label.setAlignment(Qt.AlignCenter)
        self.date_label.setText(get_persian_date())

        # Prayer times header
        self.prayer_label = QLabel("اوقات شرعی")
        self.prayer_label.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.prayer_label.setAlignment(Qt.AlignCenter)

        # Prayer time labels
        self.prayer_labels: list[QLabel] = []
        prayer_layout = QVBoxLayout()
        prayer_layout.setAlignment(Qt.AlignHCenter)
        prayer_layout.setSpacing(6)

        persian_names = [
            "اذان صبح",
            "طلوع آفتاب",
            "اذان ظهر",
            "اذان عصر",
            "غروب آفتاب",
            "اذان مغرب",
            "اذان عشاء",
            "نیمه شب شرعی",
        ]

        for persian_name in persian_names:
            row_layout = QHBoxLayout()
            name_label = QLabel(persian_name)
            name_label.setFont(QFont("Segoe UI", 12))

            time_label = QLabel("--")
            time_label.setFont(QFont("Segoe UI", 13))
            time_label.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )

            row_layout.addWidget(name_label)
            row_layout.addStretch()
            row_layout.addWidget(time_label)
            prayer_layout.addLayout(row_layout)
            self.prayer_labels.append(time_label)

        prayer_frame = QFrame()
        prayer_frame.setLayout(prayer_layout)
        prayer_frame.setFrameStyle(QFrame.Shape.StyledPanel)
        prayer_frame.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        # Current city data for coordinate lookup
        self.current_cities_data: list[dict] = []

        # Set default selections to Tehran
        provinces = DataManager.get_provinces()
        self.province_combo.addItems(provinces)
        default_province_index = provinces.index("تهران")
        self.province_combo.blockSignals(True)
        self.province_combo.setCurrentIndex(default_province_index)
        self.update_cities("تهران")

        default_city_names, _default_cities_data = DataManager.get_cities("تهران")
        default_city_index = default_city_names.index("تهران")
        self.city_combo.blockSignals(True)
        self.city_combo.setCurrentIndex(default_city_index)
        self.city_combo.setEnabled(True)
        self.city_combo.blockSignals(False)
        self.province_combo.blockSignals(False)

        # Build city and province section layouts
        city_section = QVBoxLayout()
        city_section.setContentsMargins(0, 0, 0, 0)
        city_section.setSpacing(4)
        city_section.addWidget(city_label, alignment=Qt.AlignCenter)
        city_section.addWidget(self.city_combo)
        horizontal_layout.addLayout(city_section)

        province_section = QVBoxLayout()
        province_section.setContentsMargins(0, 0, 0, 0)
        province_section.setSpacing(4)
        province_section.addWidget(province_label, alignment=Qt.AlignCenter)
        province_section.addWidget(self.province_combo)
        horizontal_layout.addLayout(province_section)

        # Add all sections to the main layout
        main_layout.addStretch()
        main_layout.addLayout(horizontal_layout)
        main_layout.addWidget(self.date_label, alignment=Qt.AlignHCenter)
        main_layout.addWidget(self.selection_info, alignment=Qt.AlignHCenter)
        main_layout.addWidget(self.prayer_label, alignment=Qt.AlignHCenter)
        main_layout.addWidget(prayer_frame)

        # Quit button
        close_button = QPushButton("خروج")
        close_button.setFont(QFont("Segoe UI", 11))
        close_button.clicked.connect(self.close)
        main_layout.addWidget(close_button, alignment=Qt.AlignHCenter)

        # GitHub link label (bottom left)
        self.github_label = LinkLabel(
            "اوقات شرعی ایران",
            "https://github.com/DLord420/Iran-Prayer-Times",
        )
        self.github_label.setFont(QFont("Segoe UI", 11))
        self.github_label.setStyleSheet("color: black; text-decoration: underline;")
        main_layout.addWidget(self.github_label, alignment=Qt.AlignLeft)
        main_layout.addStretch()

        # Initialize display
        self.update_selection_info()
        self.update_prayer_times()

    def update_selection_info(self):
        """Display the currently selected province and city."""
        selected_province = self.province_combo.currentText()
        selected_city = self.city_combo.currentText()
        self.selection_info.setText(
            f"شهر:  {selected_city}  -  استان:  {selected_province}"
        )

    def update_prayer_times(self):
        """Calculate and display prayer times for the selected city."""
        selected_city = self.city_combo.currentText()
        if not selected_city or not self.current_cities_data:
            return

        # Find city coordinates
        city_data = None
        for data in self.current_cities_data:
            if data.get("name") == selected_city:
                city_data = data
                break

        if not city_data:
            return

        lat = city_data.get("latitude")
        lon = city_data.get("longitude")
        if lat is None or lon is None:
            for prayer in self.prayer_labels:
                prayer.setText("--")
            return

        # Calculate and display prayer times
        calculator = PrayerTimesCalculator(
            latitude=lat,
            longitude=lon,
            timezone=Config.TIMEZONE,
            fajr_angle=Config.FAJR_ANGLE,
            maghrib_angle=Config.MAGHRIB_ANGLE,
            isha_angle=Config.ISHA_ANGLE,
        )
        times = calculator.calculate_times(jdatetime.date.today())
        for i in range(len(times)):
            self.prayer_labels[i].setText(
                calculator.format_time_string(times[i]).translate(_DIGIT_TRANSLATION)
            )

    def update_cities(self, province: str):
        """Update the city combo box based on the selected province."""
        self.city_combo.clear()
        if province:
            city_names, city_data = DataManager.get_cities(province)
            self.current_cities_data = city_data
            self.city_combo.addItems(city_names)
            self.city_combo.setEnabled(True)
        else:
            self.current_cities_data = []
            self.city_combo.setEnabled(False)
        self.update_selection_info()

    def on_city_changed(self, city: str):
        """Handle city selection changes by updating prayer times."""
        self.update_selection_info()
        self.update_prayer_times()


def main():
    """Entry point: validate required files, create and show the application window."""
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(str(Config.ICON_PATH)))

    # Validate that the required JSON data file exists
    json_path = Path(__file__).parent / Config.GEO_JSON_FILE
    if not json_path.exists():
        QMessageBox.critical(
            None,
            "خطا - Error",
            f"فایل اطلاعات شهری یافت نشد:\n{json_path.name}\n\n"
            f"City coordinates file not found:\n{json_path.name}",
        )
        sys.exit(1)

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
