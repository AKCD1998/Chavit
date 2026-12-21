"""Emit a SQL Server read-only catalogue check for one issued worksheet."""
import argparse
from pathlib import Path
from xml.etree import ElementTree as ET
from openpyxl import load_workbook
from count_workbook import rows_of, require

SQL = """
SET NOCOUNT ON; SET ANSI_WARNINGS ON; SET ARITHABORT ON; SET DEADLOCK_PRIORITY LOW; SET LOCK_TIMEOUT 5000;
IF ISNULL(CONVERT(nvarchar(128),SERVERPROPERTY('ServerName')),'')<>@server OR DB_NAME()<>@db
 OR NOT EXISTS(SELECT 1 FROM dbo.TCNMComp WHERE FTBchCode=@branch)
 OR NOT EXISTS(SELECT 1 FROM dbo.TCNMWaHouse WHERE FTWahCode=@warehouse AND RTRIM(FTWahName)=@warehouseName)
 BEGIN RAISERROR('Incorrect instance, database, branch or warehouse.',16,1); RETURN; END;
DECLARE @x xml; SET @x=CONVERT(xml,@input);
CREATE TABLE #issued(seq int,sku varchar(20) COLLATE DATABASE_DEFAULT PRIMARY KEY,bar varchar(25) COLLATE DATABASE_DEFAULT UNIQUE,unit nvarchar(50) COLLATE DATABASE_DEFAULT);
INSERT #issued SELECT r.value('@n','int'),r.value('@s','varchar(20)'),r.value('@b','varchar(25)'),r.value('@u','nvarchar(50)') FROM @x.nodes('/rows/r') a(r);
SELECT i.sku,p.FTPdtCode matched,1 slot,p.FTPdtSUnit unitCode,p.FCPdtSFactor factor,p.FCPdtRetPriS1 price INTO #slots FROM #issued i JOIN dbo.TCNMPdt p ON p.FTPdtBarCode1=i.bar
UNION ALL SELECT i.sku,p.FTPdtCode,2,p.FTPdtMUnit,p.FCPdtMFactor,p.FCPdtRetPriM1 FROM #issued i JOIN dbo.TCNMPdt p ON p.FTPdtBarCode2=i.bar
UNION ALL SELECT i.sku,p.FTPdtCode,3,p.FTPdtLUnit,p.FCPdtLFactor,p.FCPdtRetPriL1 FROM #issued i JOIN dbo.TCNMPdt p ON p.FTPdtBarCode3=i.bar;
SELECT i.*,CASE WHEN p.FTPdtCode IS NULL THEN 'sku_missing'
 WHEN (SELECT COUNT(*) FROM #slots s WHERE s.sku=i.sku)>1 THEN 'barcode_multiple_slots'
 WHEN m.matched IS NULL THEN 'barcode_wrong_or_missing'
 WHEN u.FTPunName IS NULL OR LTRIM(RTRIM(u.FTPunName))<>i.unit THEN 'unit'
 WHEN ISNULL(m.factor,0)<=0 OR p.FCPdtCostAvg IS NULL OR m.price IS NULL THEN 'factor_cost_price'
 WHEN ISNULL(p.FTPdtStaActive,'')<>'1' OR ISNULL(p.FTPdtStkControl,'')<>'1' THEN 'inactive_or_stock_control'
 WHEN ISNULL(p.FTPdtSrn,'')<>'2' THEN 'serial'
 WHEN ISNULL(p.FTPdtStkCode,'')<>i.sku OR ISNULL(p.FCPdtStkFac,0)<>1 THEN 'stock_key_or_factor'
 WHEN p.FTPdtName IS NULL THEN 'name_missing'
 WHEN EXISTS(SELECT 1 FROM dbo.TCNMPdtBar a WHERE a.FTPdtBarCode=i.bar AND
 (ISNULL(a.FTPdtCode,'')<>i.sku OR ISNULL(a.FTPunCode,'')<>m.unitCode OR ISNULL(a.FCPdtUnitFact,-1)<>m.factor)) THEN 'alternate_barcode_conflict' END AS reason
INTO #audit FROM #issued i LEFT JOIN dbo.TCNMPdt p ON p.FTPdtCode=i.sku
LEFT JOIN #slots m ON m.sku=i.sku AND m.matched=i.sku AND m.slot=
 (SELECT MIN(s.slot) FROM #slots s WHERE s.sku=i.sku AND s.matched=i.sku)
LEFT JOIN dbo.TCNMPdtUnit u ON u.FTPunCode=m.unitCode;
SELECT GETDATE() checkedAt, @branch branch, @warehouse warehouse, (SELECT COUNT(*) FROM dbo.TCNMPdt) catalogueRows,
 COUNT(*) checkedRows,COUNT(reason) reviewRows FROM #audit;
SELECT a.seq,a.sku,a.bar,a.unit,a.reason,s.slot,s.matched AS catalogueSKU,p.FTPdtName AS catalogueName,u.FTPunName AS catalogueUnit,s.factor,
 b.FTPdtCode AS alternateSKU,b.FTPunCode AS alternateUnit,b.FCPdtUnitFact AS alternateFactor FROM #audit a
 LEFT JOIN #slots s ON s.sku=a.sku LEFT JOIN dbo.TCNMPdt p ON p.FTPdtCode=s.matched
 LEFT JOIN dbo.TCNMPdtUnit u ON u.FTPunCode=s.unitCode LEFT JOIN dbo.TCNMPdtBar b ON b.FTPdtBarCode=a.bar
 WHERE a.reason IS NOT NULL ORDER BY a.seq,s.matched,s.slot;
"""

def quote(value):
    return "N'"+value.replace("'","''")+"'"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("server","database","branch","warehouse","warehouse-name","sheet"):p.add_argument("--"+k,required=True)
    p.add_argument("workbook")
    p.add_argument("sql",type=Path)
    a=p.parse_args()
    rows=rows_of(load_workbook(a.workbook,read_only=True)[a.sheet])
    doc=ET.Element("rows")
    for n, ((sku,bar),r) in enumerate(rows.items(),1):
        require(len(sku)<=20 and len(bar)<=25 and len(r[4])<=50,"Key wider than writer")
        ET.SubElement(doc,"r",n=str(n),s=sku,b=bar,u=r[4])
    xml=ET.tostring(doc,encoding="unicode")
    # Separate statements also work on SQL Server 2008 at compatibility level 80.
    with a.sql.open("x",encoding="utf-8-sig") as f:
        for k,v in (("server",a.server),("db",a.database),("branch",a.branch),("warehouse",a.warehouse),("warehouseName",a.warehouse_name)):
            f.write(f"DECLARE @{k} nvarchar(128); SET @{k}={quote(v)};\n")
        f.write("DECLARE @input nvarchar(max); SET @input=N'';\n")
        for pos in range(0,len(xml),1500):
            f.write("SET @input=@input+"+quote(xml[pos:pos+1500])+";\n")
        f.write(SQL)

if __name__=="__main__":
    main()
