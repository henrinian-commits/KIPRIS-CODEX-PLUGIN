from __future__ import annotations

from pathlib import Path

import pytest

from kipris_mcp.config import Settings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        api_key="test-secret-key",
        base_url="https://plus.kipris.or.kr/kipo-api/kipi",
        cache_dir=tmp_path / "cache",
        search_ttl_seconds=600,
        detail_ttl_seconds=600,
        drawing_ttl_seconds=600,
        connect_timeout_seconds=1,
        read_timeout_seconds=1,
        max_retries=3,
        max_xml_bytes=100_000,
        max_download_bytes=1_000_000,
        max_pdf_pages=50,
        max_tool_chars=10_000,
    )


@pytest.fixture
def search_xml() -> bytes:
    return b"""<?xml version='1.0' encoding='UTF-8'?>
<response>
  <header><resultCode>00</resultCode><resultMsg>NORMAL SERVICE.</resultMsg></header>
  <body><items><item>
    <inventionTitle>HBM TEST PATENT</inventionTitle>
    <applicationNumber>1020240001234</applicationNumber>
    <applicationDate>2024/01/15</applicationDate>
    <openNumber>1020250012345</openNumber>
    <openDate>2025/02/03</openDate>
    <publicationNumber>1020260000456</publicationNumber>
    <publicationDate>2026/01/04</publicationDate>
    <registerNumber>1023456780000</registerNumber>
    <registerDate>2026/03/20</registerDate>
    <applicantName>Samsung Electronics</applicantName>
    <ipcNumber>H10B 80/00</ipcNumber>
    <registerStatus>Registration</registerStatus>
    <astrtCont>Stacked memory abstract.</astrtCont>
  </item></items></body>
  <count><numOfRows>20</numOfRows><pageNo>1</pageNo><totalCount>1</totalCount></count>
</response>"""


@pytest.fixture
def detail_xml() -> bytes:
    return b"""<?xml version='1.0' encoding='UTF-8'?>
<response>
  <header><resultCode>00</resultCode><resultMsg>NORMAL SERVICE.</resultMsg></header>
  <body><item>
    <biblioSummaryInfoArray><biblioSummaryInfo>
      <applicationDate>2024.01.15</applicationDate>
      <applicationFlag>Patent</applicationFlag>
      <applicationNumber>10-2024-0001234</applicationNumber>
      <claimCount>3</claimCount>
      <inventionTitle>HBM TEST PATENT</inventionTitle>
      <inventionTitleEng>HBM test patent</inventionTitleEng>
      <openDate>2025.02.03</openDate>
      <openNumber>10-2025-0012345</openNumber>
      <publicationNumber>10-2026-0000456</publicationNumber>
      <publicationDate>2026.01.04</publicationDate>
      <registerNumber>10-2345678</registerNumber>
      <registerDate>2026.03.20</registerDate>
      <registerStatus>Registration</registerStatus>
    </biblioSummaryInfo></biblioSummaryInfoArray>
    <ipcInfoArray><ipcInfo><ipcNumber>H10B 80/00</ipcNumber></ipcInfo></ipcInfoArray>
    <abstractInfoArray><abstractInfo>
      <astrtCont>Stacked memory abstract.</astrtCont>
    </abstractInfo></abstractInfoArray>
    <claimInfoArray><claimInfo>
      <claim>Claim text must not be exposed.</claim>
    </claimInfo></claimInfoArray>
    <applicantInfoArray><applicantInfo>
      <name>Samsung Electronics</name><engName>Samsung Electronics</engName>
      <code>123</code><country>KR</country><address>private address</address>
    </applicantInfo></applicantInfoArray>
    <inventorInfoArray><inventorInfo>
      <name>Inventor One</name><country>KR</country><address>private address</address>
    </inventorInfo></inventorInfoArray>
    <priorityInfoArray><priorityInfo>
      <priorityApplicationCountry>KR</priorityApplicationCountry>
      <priorityApplicationDate>2023.01.10</priorityApplicationDate>
      <priorityApplicationNumber>1020230000001</priorityApplicationNumber>
    </priorityInfo></priorityInfoArray>
    <legalStatusInfoArray><legalStatusInfo>
      <receiptDate>2024.01.15</receiptDate><documentName>Application</documentName>
      <commonCodeName>Accepted</commonCodeName>
    </legalStatusInfo></legalStatusInfoArray>
    <imagePathInfo><docName>a.jpg</docName><largePath>https://file.kipris.or.kr/a.jpg</largePath></imagePathInfo>
  </item></body>
  <count><numOfRows>1</numOfRows><pageNo>1</pageNo><totalCount>1</totalCount></count>
</response>"""
