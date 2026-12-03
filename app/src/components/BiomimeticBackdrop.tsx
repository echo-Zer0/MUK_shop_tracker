import React, {useEffect, useRef} from 'react';
import {
  AccessibilityInfo,
  Animated,
  Easing,
  StyleSheet,
  View,
} from 'react-native';
import {bioColors} from '../theme/biomimetic';

export function BiomimeticBackdrop() {
  const growAnim = useRef(new Animated.Value(0.35)).current;
  const opacityAnim = useRef(new Animated.Value(0.15)).current;
  const breatheAnim = useRef(new Animated.Value(1)).current;

  useEffect(() => {
    let active = true;
    let loop: Animated.CompositeAnimation | null = null;

    AccessibilityInfo.isReduceMotionEnabled()
      .then(reduced => {
        if (!active) {
          return;
        }
        if (reduced) {
          growAnim.setValue(1);
          opacityAnim.setValue(0.9);
          breatheAnim.setValue(1);
          return;
        }

        Animated.parallel([
          Animated.timing(growAnim, {
            toValue: 1,
            duration: 1100,
            easing: Easing.out(Easing.cubic),
            useNativeDriver: true,
          }),
          Animated.timing(opacityAnim, {
            toValue: 1,
            duration: 1100,
            easing: Easing.out(Easing.cubic),
            useNativeDriver: true,
          }),
        ]).start(() => {
          if (!active) {
            return;
          }
          loop = Animated.loop(
            Animated.sequence([
              Animated.timing(breatheAnim, {
                toValue: 1.05,
                duration: 2000,
                easing: Easing.inOut(Easing.sin),
                useNativeDriver: true,
              }),
              Animated.timing(breatheAnim, {
                toValue: 1,
                duration: 2000,
                easing: Easing.inOut(Easing.sin),
                useNativeDriver: true,
              }),
            ]),
          );
          loop.start();
        });
      })
      .catch(() => {
        growAnim.setValue(1);
        opacityAnim.setValue(1);
      });

    return () => {
      active = false;
      loop?.stop();
    };
  }, [breatheAnim, growAnim, opacityAnim]);

  const combinedScale = Animated.multiply(growAnim, breatheAnim);

  return (
    <View
      pointerEvents="none"
      accessible={false}
      style={StyleSheet.absoluteFill}>
      <View style={styles.deepTop} />
      <View style={styles.deepBottom} />
      <Animated.View
        style={[
          styles.cellTopRight,
          {
            opacity: opacityAnim,
            transform: [{scale: combinedScale}],
          },
        ]}
      />
      <Animated.View
        style={[
          styles.cellBottomLeft,
          {
            opacity: opacityAnim,
            transform: [{scale: combinedScale}],
          },
        ]}
      />
    </View>
  );
}

export function OrganicIconOrb({size = 40}: {size?: number}) {
  const breathe = useRef(new Animated.Value(1)).current;

  useEffect(() => {
    let active = true;
    let loop: Animated.CompositeAnimation | null = null;

    AccessibilityInfo.isReduceMotionEnabled()
      .then(reduced => {
        if (!active || reduced) {
          return;
        }
        loop = Animated.loop(
          Animated.sequence([
            Animated.timing(breathe, {
              toValue: 1.06,
              duration: 2000,
              easing: Easing.inOut(Easing.sin),
              useNativeDriver: true,
            }),
            Animated.timing(breathe, {
              toValue: 1,
              duration: 2000,
              easing: Easing.inOut(Easing.sin),
              useNativeDriver: true,
            }),
          ]),
        );
        loop.start();
      })
      .catch(() => undefined);

    return () => {
      active = false;
      loop?.stop();
    };
  }, [breathe]);

  return (
    <Animated.View
      pointerEvents="none"
      accessible={false}
      style={[
        styles.iconOrb,
        {
          width: size,
          height: size,
          borderTopLeftRadius: size * 0.6,
          borderTopRightRadius: size * 0.4,
          borderBottomRightRadius: size * 0.65,
          borderBottomLeftRadius: size * 0.35,
          transform: [{scale: breathe}],
        },
      ]}
    />
  );
}

const styles = StyleSheet.create({
  deepTop: {
    flex: 1,
    backgroundColor: bioColors.deep,
  },
  deepBottom: {
    flex: 1,
    backgroundColor: bioColors.deep2,
  },
  cellTopRight: {
    position: 'absolute',
    top: -40,
    right: -45,
    width: 210,
    height: 210,
    borderTopLeftRadius: 120,
    borderTopRightRadius: 85,
    borderBottomRightRadius: 65,
    borderBottomLeftRadius: 140,
    borderWidth: 2,
    borderColor: 'rgba(0, 255, 65, 0.35)',
    backgroundColor: 'rgba(0, 255, 65, 0.10)',
  },
  cellBottomLeft: {
    position: 'absolute',
    bottom: -55,
    left: -50,
    width: 240,
    height: 240,
    borderTopLeftRadius: 75,
    borderTopRightRadius: 145,
    borderBottomRightRadius: 110,
    borderBottomLeftRadius: 135,
    borderWidth: 2,
    borderColor: 'rgba(0, 255, 255, 0.30)',
    backgroundColor: 'rgba(0, 255, 255, 0.08)',
  },
  iconOrb: {
    backgroundColor: 'rgba(255, 153, 153, 0.42)',
    borderWidth: 1.5,
    borderColor: bioColors.blush,
    shadowColor: bioColors.blush,
    shadowOffset: {width: 0, height: 0},
    shadowOpacity: 0.65,
    shadowRadius: 14,
    elevation: 4,
  },
});
