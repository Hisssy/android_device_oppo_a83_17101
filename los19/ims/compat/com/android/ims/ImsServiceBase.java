package com.android.ims;

import android.app.PendingIntent;
import android.os.Message;
import android.telephony.ims.ImsCallProfile;

import com.android.ims.internal.IImsCallSession;
import com.android.ims.internal.IImsCallSessionListener;
import com.android.ims.internal.IImsConfig;
import com.android.ims.internal.IImsEcbm;
import com.android.ims.internal.IImsMultiEndpoint;
import com.android.ims.internal.IImsRegistrationListener;
import com.android.ims.internal.IImsService;
import com.android.ims.internal.IImsUt;

/**
 * Compatibility copy of Android 9's com.android.ims.ImsServiceBase for the
 * prebuilt Pie MediaTek ImsService.apk running on LineageOS 19.1.
 */
public abstract class ImsServiceBase {
    private final class ImsServiceBinder extends IImsService.Stub {
        @Override
        public int open(int phoneId, int serviceClass, PendingIntent incomingCallIntent,
                IImsRegistrationListener listener) {
            return onOpen(phoneId, serviceClass, incomingCallIntent, listener);
        }

        @Override
        public void close(int serviceId) {
            onClose(serviceId);
        }

        @Override
        public boolean isConnected(int serviceId, int serviceType, int callType) {
            return onIsConnected(serviceId, serviceType, callType);
        }

        @Override
        public boolean isOpened(int serviceId) {
            return onIsOpened(serviceId);
        }

        @Override
        public void setRegistrationListener(int serviceId, IImsRegistrationListener listener) {
            onSetRegistrationListener(serviceId, listener);
        }

        @Override
        public void addRegistrationListener(int phoneId, int serviceClass,
                IImsRegistrationListener listener) {
            onAddRegistrationListener(phoneId, serviceClass, listener);
        }

        @Override
        public ImsCallProfile createCallProfile(int serviceId, int serviceType, int callType) {
            return onCreateCallProfile(serviceId, serviceType, callType);
        }

        @Override
        public IImsCallSession createCallSession(int serviceId, ImsCallProfile profile,
                IImsCallSessionListener listener) {
            return onCreateCallSession(serviceId, profile, listener);
        }

        @Override
        public IImsCallSession getPendingCallSession(int serviceId, String callId) {
            return onGetPendingCallSession(serviceId, callId);
        }

        @Override
        public IImsUt getUtInterface(int serviceId) {
            return onGetUtInterface(serviceId);
        }

        @Override
        public IImsConfig getConfigInterface(int phoneId) {
            return onGetConfigInterface(phoneId);
        }

        @Override
        public void turnOnIms(int phoneId) {
            onTurnOnIms(phoneId);
        }

        @Override
        public void turnOffIms(int phoneId) {
            onTurnOffIms(phoneId);
        }

        @Override
        public IImsEcbm getEcbmInterface(int serviceId) {
            return onGetEcbmInterface(serviceId);
        }

        @Override
        public void setUiTTYMode(int serviceId, int uiTtyMode, Message onComplete) {
            onSetUiTTYMode(serviceId, uiTtyMode, onComplete);
        }

        @Override
        public IImsMultiEndpoint getMultiEndpointInterface(int serviceId) {
            return onGetMultiEndpointInterface(serviceId);
        }
    }

    private ImsServiceBinder mBinder;

    public ImsServiceBinder getBinder() {
        if (mBinder == null) {
            mBinder = new ImsServiceBinder();
        }
        return mBinder;
    }

    protected int onOpen(int phoneId, int serviceClass, PendingIntent incomingCallIntent,
            IImsRegistrationListener listener) {
        return 0;
    }

    protected void onClose(int serviceId) {}

    protected boolean onIsConnected(int serviceId, int serviceType, int callType) {
        return false;
    }

    protected boolean onIsOpened(int serviceId) {
        return false;
    }

    protected void onSetRegistrationListener(int serviceId, IImsRegistrationListener listener) {}

    protected void onAddRegistrationListener(int phoneId, int serviceClass,
            IImsRegistrationListener listener) {}

    protected ImsCallProfile onCreateCallProfile(int serviceId, int serviceType, int callType) {
        return null;
    }

    protected IImsCallSession onCreateCallSession(int serviceId, ImsCallProfile profile,
            IImsCallSessionListener listener) {
        return null;
    }

    protected IImsCallSession onGetPendingCallSession(int serviceId, String callId) {
        return null;
    }

    protected IImsUt onGetUtInterface(int serviceId) {
        return null;
    }

    protected IImsConfig onGetConfigInterface(int phoneId) {
        return null;
    }

    protected void onTurnOnIms(int phoneId) {}

    protected void onTurnOffIms(int phoneId) {}

    protected IImsEcbm onGetEcbmInterface(int serviceId) {
        return null;
    }

    protected void onSetUiTTYMode(int serviceId, int uiTtyMode, Message onComplete) {}

    protected IImsMultiEndpoint onGetMultiEndpointInterface(int serviceId) {
        return null;
    }
}
