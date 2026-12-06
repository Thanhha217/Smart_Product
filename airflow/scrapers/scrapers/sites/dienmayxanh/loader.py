from scrapers.base.loader import BaseProductLoader
from itemloaders.processors import MapCompose


class DienmayxanhLoader(BaseProductLoader):
    days_for_return_in = MapCompose(int)
    # warranty: the base loader's warranty_months ("bảo hành chính hãng 2 năm" -> 24 months);
    # the old keep_only_numbers * 12 turned "12 tháng" into 144 months.
