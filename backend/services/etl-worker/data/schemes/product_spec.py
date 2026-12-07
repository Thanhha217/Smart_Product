from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class ProductSpec(SQLModel, table=True):
    """One technical specification of a product, as the shop's product page shows it (T7).

    Read by the crawler from the page's structured data (airflow/scrapers/scrapers/base/specs.py);
    group/key/value are the shop's own words, unchanged. source_url is the page it came from and
    scraped_at when it was read. A product crawled again gets its rows replaced.
    """
    __tablename__ = "product_spec"

    id: Optional[int] = Field(default=None, primary_key=True)
    product_id: int = Field(foreign_key="product.id", index=True)
    group_name: Optional[str] = None      # "Bộ xử lý", "Kích thước - Khối lượng - Pin"; NULL when the page gives none
    spec_key: str                         # "Khối lượng máy"
    spec_value: str                       # "Nặng 1.36 kg"
    source_url: str
    scraped_at: datetime
