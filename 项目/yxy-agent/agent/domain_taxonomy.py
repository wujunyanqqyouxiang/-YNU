#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Canonical policy-domain signals shared by routing and retrieval."""
from __future__ import annotations


DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "奖助": ("奖学金", "助学金", "励志", "国家奖", "资助", "困难", "认定",
             "补助", "助学贷款", "勤工助学", "减免"),
    "学籍": ("学籍", "休学", "复学", "保留学籍", "退学", "学业警示", "毕业",
             "结业", "肄业", "转专业", "转学", "修读年限", "注册", "入学资格"),
    "成绩": ("成绩", "课程", "考核", "绩点", "学分", "补考", "缓考", "重修",
             "复核", "考试违纪", "评卷"),
    "收费": ("学费", "住宿费", "缴费", "欠费", "收费", "退费", "财务"),
    "公寓": ("公寓", "宿舍", "住宿", "门禁", "用电", "记分"),
    "场馆": ("场馆", "图书馆", "体育", "借阅", "预约"),
}


def domains_for_title(title: str) -> frozenset[str]:
    """Return routed domains explicitly signaled by a policy title.

    Titles are used as conservative metadata. The retriever keeps unclassified
    results as fallback evidence and only demotes titles classified into a
    different domain.
    """
    value = str(title or "").casefold()
    return frozenset(
        domain
        for domain, keywords in DOMAIN_KEYWORDS.items()
        if any(keyword.casefold() in value for keyword in keywords)
    )
