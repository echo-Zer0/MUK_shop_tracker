import React, {useCallback, useEffect, useState} from 'react';
import {ActivityIndicator, StyleSheet, View} from 'react-native';
import {NavigationContainer} from '@react-navigation/native';
import {createNativeStackNavigator} from '@react-navigation/native-stack';
import {getMeApi} from '../api/auth';
import {isNetworkError, setOnUnauthorized} from '../api/client';
import {BiomimeticBackdrop} from '../components/BiomimeticBackdrop';
import {DailyReportScreen} from '../screens/DailyReportScreen';
import {ForgotPasswordScreen} from '../screens/ForgotPasswordScreen';
import {HomeScreen} from '../screens/HomeScreen';
import {LoginScreen} from '../screens/LoginScreen';
import {ManageInfoScreen} from '../screens/ManageInfoScreen';
import {PendingUploadsScreen} from '../screens/PendingUploadsScreen';
import {RecorderScreen} from '../screens/RecorderScreen';
import {ScannerScreen} from '../screens/ScannerScreen';
import {processQueue, startQueueListeners} from '../services/queue';
import {
  getAuthToken,
  getSavedEmployee,
  saveAuthSession,
} from '../services/secureStore';
import {bioColors} from '../theme/biomimetic';
import {Employee, RootStackParamList} from '../types';

const Stack = createNativeStackNavigator<RootStackParamList>();

export function AppNavigator() {
  const [booting, setBooting] = useState(true);
  const [employee, setEmployee] = useState<Employee | null>(null);
  const [isAuthenticated, setIsAuthenticated] = useState(false);

  const handleForceLogin = useCallback(() => {
    setIsAuthenticated(false);
    setEmployee(null);
  }, []);

  useEffect(() => {
    setOnUnauthorized(handleForceLogin);
    const stopQueue = startQueueListeners(handleForceLogin);

    (async () => {
      try {
        const token = await getAuthToken();
        if (!token) {
          setIsAuthenticated(false);
          return;
        }
        const cachedEmployee = await getSavedEmployee();
        try {
          const fresh = await getMeApi();
          await saveAuthSession(token, fresh);
          setEmployee(fresh);
          setIsAuthenticated(true);
          processQueue(true).catch(() => undefined);
        } catch (err) {
          if (isNetworkError(err) && cachedEmployee) {
            setEmployee(cachedEmployee);
            setIsAuthenticated(true);
          } else {
            setIsAuthenticated(false);
          }
        }
      } finally {
        setBooting(false);
      }
    })();

    return () => {
      setOnUnauthorized(null);
      stopQueue();
    };
  }, [handleForceLogin]);

  if (booting) {
    return (
      <View style={styles.bootCenter}>
        <BiomimeticBackdrop />
        <ActivityIndicator size="large" color={bioColors.cyan} />
      </View>
    );
  }

  return (
    <NavigationContainer>
      <Stack.Navigator
        screenOptions={{
          headerStyle: {backgroundColor: bioColors.deep},
          headerTintColor: bioColors.textPrimary,
          headerTitleStyle: {fontWeight: '600'},
          contentStyle: {backgroundColor: bioColors.deep},
        }}>
        {isAuthenticated ? (
          <>
            <Stack.Screen name="Home" options={{headerShown: false}}>
              {props => (
                <HomeScreen
                  {...props}
                  employee={employee}
                  onLogout={handleForceLogin}
                />
              )}
            </Stack.Screen>
            <Stack.Screen
              name="Scanner"
              component={ScannerScreen}
              options={{title: 'Scan Shop QR'}}
            />
            <Stack.Screen
              name="Recorder"
              component={RecorderScreen}
              options={{title: 'Record Visit'}}
            />
            <Stack.Screen
              name="PendingUploads"
              component={PendingUploadsScreen}
              options={{title: 'Pending Uploads'}}
            />
            <Stack.Screen
              name="DailyReport"
              component={DailyReportScreen}
              options={{title: 'Daily DSR Report'}}
            />
            <Stack.Screen
              name="ManageInfo"
              options={{title: 'Edit DSR & Agents'}}>
              {() => (
                <ManageInfoScreen
                  employee={employee}
                  onEmployeeUpdated={emp => setEmployee(emp)}
                />
              )}
            </Stack.Screen>
          </>
        ) : (
          <>
            <Stack.Screen name="Login" options={{headerShown: false}}>
              {props => (
                <LoginScreen
                  {...props}
                  onLoginSuccess={emp => {
                    setEmployee(emp);
                    setIsAuthenticated(true);
                    processQueue(true).catch(() => undefined);
                  }}
                />
              )}
            </Stack.Screen>
            <Stack.Screen
              name="ForgotPassword"
              component={ForgotPasswordScreen}
              options={{title: 'Forgot Password'}}
            />
          </>
        )}
      </Stack.Navigator>
    </NavigationContainer>
  );
}

const styles = StyleSheet.create({
  bootCenter: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    backgroundColor: bioColors.deep,
  },
});
