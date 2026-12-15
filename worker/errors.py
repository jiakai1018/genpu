"""幫手程式的錯誤型別。"""


class JobError(Exception):
    """工作失敗；str(e) 是要寫進 error 欄位、給使用者看的中文訊息。"""
