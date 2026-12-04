"""Registry for local procurement ingestion and source acceptance."""
from dataclasses import dataclass

LICENSE = "https://data.gov.tw/license"
PCC = "行政院公共工程委員會"
TAICHUNG = "https://newdatacenter.taichung.gov.tw/api/v1/no-auth/resource.download?rid="


@dataclass(frozen=True)
class Source:
    agency: str
    dataset: str
    kind: str
    coverage: str
    frequency: str
    status: str
    url: str = ""
    adapter: str = ""
    agency_code: str = ""
    license: str = LICENSE

    @property
    def catalog(self):
        return f"https://data.gov.tw/dataset/{self.dataset}"


SOURCES = {
    "taichung-social": Source(
        "臺中市政府社會局", "177096", "forecast", "115 年度公告金額以上預定招標",
        "不定期", "local_verified", TAICHUNG + "d06e28b8-2fc9-4abd-bdb1-28524e06570b",
        "social_json", "387120000J",
    ),
    "taichung-land": Source(
        "臺中市政府地政局", "176876", "forecast", "115 年度公告金額以上預定招標",
        "不定期", "local_verified", TAICHUNG + "4c54ca5c-00ba-49c0-9aba-b4e74a0b9984",
        "plan_csv", "387160000A",
    ),
    "fnp-lease": Source(
        "財政部國有財產署", "9656", "lease", "國有非公用不動產近期標租批次",
        "不定期", "local_verified",
        "https://esvc.fnp.gov.tw/openDataSource?area=all&format=json&source=RtPost", "lease_json",
    ),
    "taisugar-landscape": Source("台灣糖業股份有限公司", "169062", "asset_tender",
                                  "景觀植栽招標及歷史紀錄，非全公司採購", "不定期", "web_sample_candidate",
                                  "https://www.taisugar.com.tw/chinese/PropertyOpenData.ashx?pid=3",
                                  "taisugar_json"),
    "twport-hq": Source("臺灣港務股份有限公司", "10193", "tender_notice",
                        "總公司招標公告 API 候選，非各港分公司完整涵蓋", "不定期", "web_sample_candidate",
                        "https://www.twport.com.tw/OpenDataApi/api/News/Tender?company=TPIC&format=json&lang=zh-TW",
                        "twport_json"),
}
