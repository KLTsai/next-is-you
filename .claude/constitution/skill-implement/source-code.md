# Rule 1 - 程式與測試符合 `CODING_STANDARDS.md` [Must]

- 寫程式或測試之前，必須讀過專案根目錄的 `CODING_STANDARDS.md`
- 標 hard 的規則不可違反；標 judgement 的規則有理由時可以例外，並在回報寫出理由

## Good Example
- 期望的時間直接寫出來，讀的人自己就能核對

```text
CODING_STANDARDS.md 的規則 2 (hard)：
Write expected values as literals the reader can check by hand
```

```python
# 10:00 的看診，提前 30 分鐘提醒
assert reminder.time == "09:30"
```

## Bad Example
- 期望值用和程式相同的算法算出來，算法寫錯時，兩邊一起錯，測試還是通過

```text
CODING_STANDARDS.md 的規則 2 (hard)：
Write expected values as literals the reader can check by hand
```

```python
# 10:00 的看診，提前 30 分鐘提醒
assert reminder.time == visit_time - timedelta(minutes=30)
```
