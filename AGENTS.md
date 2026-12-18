# งานนับสต๊อกใน Edit Chavit

เมื่อสั่งออกใบนับเก็บตกสำหรับวันถัดไป ให้ใช้ [sc-stockcount-document](.agents/skills/sc-stockcount-document/SKILL.md) เพื่อตรวจรอบปิดร้านล่าสุดที่ Morning Full Sync ขึ้น `branch_stock: APPLIED` และใส่ยอดจาก snapshot ของสาขาและคลังรอบนั้นลงคอลัมน์ F

เมื่อได้รับ PDF ผลนับ ให้ใช้ [sc-stockcount-document](.agents/skills/sc-stockcount-document/SKILL.md) เพื่อหา Excel ฉบับแจกใน StockDay จากหัวและท้ายบนกระดาษ แล้วกรอกผลนับ H–K ใช้ตัวตรวจในสกิลก่อนส่ง Excel ทุกครั้ง หาก StockDay หา Excel ฉบับแจกไม่พบหรือพบหลายฉบับ ให้รายงานหลักฐานที่ขาดและสถานะรอตรวจ

เมื่อสั่งประมวลผล, Morning, Preview หรือบันทึกผลนับยังไม่อนุมัติ ให้ใช้ตาราง API รายสาขาจากสกิลเดียวกัน โดยเฉพาะไฟล์ใหม่ของ 005 ใช้ `/api/stock-count-jobs-005` และใบ TEST ของ 003/005 ใช้กติกาทดสอบที่ผู้ใช้อนุญาตพร้อมเลขเอกสารขึ้นต้น TEST
