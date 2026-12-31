Feature: 停止追蹤

  Background:
    Given "小美" 是已登入的設定者
    And 看診號碼 85 正在追蹤中，通知對象是 "媽媽"

  Rule: 沒有 LINE 通知正在傳送時，停止後追蹤必須立刻結束

    Example: 沒有給媽媽的 LINE 通知正在傳送
      When "小美" 停止看診號碼 85 的追蹤
      Then 看診號碼 85 的追蹤已結束，原因是 "設定者停止"
