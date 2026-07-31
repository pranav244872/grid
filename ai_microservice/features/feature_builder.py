"""
Single Canonical Feature Engineering Module for Flipkart GRiD 8.0.
Ensures 100% mathematical parity between training (pandas vectorized) and live serving (scalar Python).
"""

import pandas as pd
import numpy as np

BASE_FEATURES = [
    'session_duration_sec', 'total_product_actions', 'detail_views',
    'remove_from_cart_count', 'unique_skus_viewed', 'search_count',
    'search_click_count', 'avg_price_bucket', 'max_price_bucket',
    'unique_categories_viewed', 'same_category_ratio', 'search_result_ctr'
]

FEATURE_NAMES = BASE_FEATURES + [
    'price_range', 'actions_per_sec', 'detail_per_sku', 'search_ctr',
    'has_removal', 'duration_per_action', 'remove_ratio', 'detail_ratio',
    'search_ratio', 'is_high_price', 'is_low_price', 'multi_sku'
]

def compute_features_dict(raw_session: dict) -> dict:
    """Computes all 24 engineered features for a single raw session dict."""
    s_dur = float(raw_session.get('session_duration_sec', 0.0))
    t_act = float(raw_session.get('total_product_actions', 0.0))
    d_view = float(raw_session.get('detail_views', 0.0))
    r_cart = float(raw_session.get('remove_from_cart_count', 0.0))
    u_skus = float(raw_session.get('unique_skus_viewed', 1.0))
    s_cnt = float(raw_session.get('search_count', 0.0))
    s_clk = float(raw_session.get('search_click_count', 0.0))
    a_price = float(raw_session.get('avg_price_bucket', 7.0))
    m_price = float(raw_session.get('max_price_bucket', 7.0))
    u_cats = float(raw_session.get('unique_categories_viewed', 0.0))
    s_ratio = float(raw_session.get('same_category_ratio', 0.5))
    s_ctr_r = float(raw_session.get('search_result_ctr', 0.0))

    return {
        'session_duration_sec': s_dur,
        'total_product_actions': t_act,
        'detail_views': d_view,
        'remove_from_cart_count': r_cart,
        'unique_skus_viewed': u_skus,
        'search_count': s_cnt,
        'search_click_count': s_clk,
        'avg_price_bucket': a_price,
        'max_price_bucket': m_price,
        'unique_categories_viewed': u_cats,
        'same_category_ratio': s_ratio,
        'search_result_ctr': s_ctr_r,
        'price_range': m_price - a_price,
        'actions_per_sec': t_act / (s_dur + 1.0),
        'detail_per_sku': d_view / (u_skus + 1.0),
        'search_ctr': s_clk / (s_cnt + 1.0),
        'has_removal': 1 if r_cart > 0 else 0,
        'duration_per_action': s_dur / (t_act + 1.0),
        'remove_ratio': r_cart / (t_act + 1.0),
        'detail_ratio': d_view / (t_act + 1.0),
        'search_ratio': s_cnt / (t_act + 1.0),
        'is_high_price': 1 if m_price >= 8.0 else 0,
        'is_low_price': 1 if m_price <= 4.0 else 0,
        'multi_sku': 1 if u_skus >= 4 else 0
    }

def compute_features_vectorized(df: pd.DataFrame) -> pd.DataFrame:
    """Computes all 24 engineered features for a DataFrame of raw sessions."""
    df_out = df.copy()
    df_out[BASE_FEATURES] = df_out[BASE_FEATURES].fillna(0)

    df_out['price_range'] = df_out['max_price_bucket'] - df_out['avg_price_bucket']
    df_out['actions_per_sec'] = df_out['total_product_actions'] / (df_out['session_duration_sec'] + 1.0)
    df_out['detail_per_sku'] = df_out['detail_views'] / (df_out['unique_skus_viewed'] + 1.0)
    df_out['search_ctr'] = df_out['search_click_count'] / (df_out['search_count'] + 1.0)
    df_out['has_removal'] = (df_out['remove_from_cart_count'] > 0).astype(int)
    df_out['duration_per_action'] = df_out['session_duration_sec'] / (df_out['total_product_actions'] + 1.0)
    df_out['remove_ratio'] = df_out['remove_from_cart_count'] / (df_out['total_product_actions'] + 1.0)
    df_out['detail_ratio'] = df_out['detail_views'] / (df_out['total_product_actions'] + 1.0)
    df_out['search_ratio'] = df_out['search_count'] / (df_out['total_product_actions'] + 1.0)
    df_out['is_high_price'] = (df_out['max_price_bucket'] >= 8.0).astype(int)
    df_out['is_low_price'] = (df_out['max_price_bucket'] <= 4.0).astype(int)
    df_out['multi_sku'] = (df_out['unique_skus_viewed'] >= 4).astype(int)

    return df_out[FEATURE_NAMES]
