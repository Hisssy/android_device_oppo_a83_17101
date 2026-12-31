package com.android.ims;

import android.content.Context;

/** Stores the legacy IMS application's previous subscription ID per slot. */
public final class A83SuppServStore {
    private static final String PREFS_NAME = "a83_suppserv";

    private A83SuppServStore() {}

    public static String getPreviousSubId(Context context, int phoneId, String fallback) {
        return context.createDeviceProtectedStorageContext()
                .getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                .getString(Integer.toString(phoneId), fallback);
    }

    public static void savePreviousSubId(Context context, int phoneId, String subId) {
        context.createDeviceProtectedStorageContext()
                .getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                .edit().putString(Integer.toString(phoneId), subId).apply();
    }
}
